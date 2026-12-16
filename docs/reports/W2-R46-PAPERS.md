# W2 R46 论文工作流、文件夹与审核 API

源码提交：`3fb37a34`。起点 `04fe63b2`。未改 W3 `lib/Identity`/`tests/r46_identity`、W4 模板和资源，未写中央或其他工作树。

## 变更路径

- `deploy/coder-candidate/r45/thesis/lab_papers/appinfo/routes.php`
- `deploy/coder-candidate/r45/thesis/lab_papers/lib/Controller/PageController.php`
- `deploy/coder-candidate/r45/thesis/lab_papers/lib/Controller/V2Controller.php`
- `deploy/coder-candidate/r45/thesis/tests/r46_api/run.sh`
- `deploy/coder-candidate/r45/thesis/tests/r46_api/run_v2.py`
- `deploy/coder-candidate/r45/thesis/tests/r46_api/w3_stub/Directory.php`
- `deploy/coder-candidate/r45/thesis/tests/r46_api/w4_template/workspace.php`
- `deploy/coder-candidate/r45/thesis/tests/r46_api/samples/*.json`

## 可复跑命令与实际结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
bash deploy/coder-candidate/r45/thesis/tests/r46_api/run.sh
# R46 v2 API PASS (chunk/resume/submit/return/revise/reassign/approve/queue/receipt/export)

python3 -B -m unittest discover -s deploy/coder-candidate/r45/thesis -p test_workflow.py
# Ran 9 tests OK

python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS same title across two years, selected year delivered once
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False
```

隔离 `run.sh` 使用中央 `target/review-r45.Q8MXYK2w` 的 `prep.sh` 建立临时 Nextcloud 34，并注入：
- W3 `Identity\Directory` 测试替身；
- W4 最小 `templates/workspace.php` 替身；
- W1 格式的合成回执样例（生成的临时回执，不是现场产物）。

测试覆盖：两学生（student1/student2）、两导师（advisor1/advisor2）、管理员 admin；创建论文、导师选择、`01-论文材料` 分片初始化/重复 init 续传、分片上传、complete、下载、提交、带意见退回、修订新版本、重新提交、首次审批编号、重复确认、W1 队列 manifest/READY、合成回执有效/无效、改派导师、学生隔离、CSV 导出、批量导出状态。另保留旧 v1 `cloud-paper-web.py` 和单测回归。

## 接口实现

已实现路由前缀 `/index.php/apps/lab_papers/api/v2`：

- `GET /me`、`GET /papers`（支持 `scope=mine|review|all`、筛选、分页）、`GET /papers/{id}`；
- `POST /papers`、`POST /papers/{id}/{save|submit|return|approve|revise|reassign}`（带 revision）；
- `GET/POST /papers/{id}/files`、`mkdir`、`rename`、`delete`、`import`、`init`、`chunk`、`complete`、`download?fileId=`；
- `GET /directory`、`POST /assign`、`GET /export`、`POST /exports`、`GET /exports/{id}`；
- 旧 `/` 在 W4 `templates/workspace.php` 存在时渲染 workspace，并传入真实 `apiBase` 与 `requestToken`；`/workspace` 同上；`/legacy` 保留旧页面；旧 v1 POST 写入在 W3 Directory 存在时拒绝，不能绕开新授权。

审批时写：
- 编号 `LAB-<archiveYear>-<4位流水>`，首次审批分配并保留；
- 队列 `v2_queue_root/<paperId>/v<version>/`：`manifest.json`（schema=2、人数快照、metadata、files）、`files/<path>`、`READY`；
- 队列先在隐藏临时目录准备，再原子 rename；
- 回执读取 `v2_receipt_root/<paperId>/v<version>.json`，校验 schema/paper/version/number/manifestSha256/archivedAt，未匹配保持 queued。

## 模拟范围与接口差异

- W3 的 `Directory` 在本树不存在时，v2 API 返回 `503 v2_unavailable`；测试使用 `tests/r46_api/w3_stub/Directory.php` 替身。生产不加载测试替身。
- W4 `workspace.php` 只作为测试替身；本树未改 W4 文件。W4 需按 `apiBase`/`requestToken` 渲染。
- W1 队列/回执为合成样例；真实消费程序未在本轮运行，`v2_queue_root`/`v2_receipt_root` 为可配置隔离路径。
- 通知目前写入论文详情的 `notifications` 和历史记录（退回通知），未接 Nextcloud 通知中心或邮件服务。
- 导出提供 CSV 台账和异步导出状态；未实现 XLSX 二进制和单独的审核/文件清单/单篇导出类型，需按 W4/现场要求补。
- `GET /directory` 若 W3 未提供 `directory/users/all` 方法则返回空列表；`assign` 依赖 W3 实现。
- 旧 v1 数据、旧回执读取路径和旧页面保留；未迁移、覆盖或删除旧档。旧 v1 写操作在有 W3 Directory 时被拒绝。
- 真实文件导入使用 Nextcloud 当前用户 `IRootFolder` 节点权限；隔离测试主要走分片上传，未覆盖所有 DAV 节点权限边界。
- 未实现独立备份状态验证（返回 `unverified`），未验证真实 NAS、现场密钥、真实 watcher。

## 合流依赖与回退

- 合流顺序依赖：W3 `Identity\Directory` 注入 → W2 API → W4 `workspace.php` → W1 队列消费者/回执生成。W1 消费 `nextcloud-data/lab_papers_v2` 的已发布批次；W2 不直接写现场。
- 回退：停用 `lab_papers` 应用或关闭入口；保留 `data/lab_papers/v2` 数据、旧 `data/lab_papers`、旧回执和队列目录；移除新增路由/配置不删除论文文件；不迁移历史目录，不将 queued 标为已归档。
- 现场验收前保持新版写入默认关闭；本提交未部署、未上传代码。
