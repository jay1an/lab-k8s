# W2 R46 第三轮 · 大文件、撤权与资料导出

源码提交：`1666ac8f`。起点 `e70e11a9`。仅改本树 W2 业务代码、路由和 `tests/r46_api`，未写中央/他人树。

## 复跑命令与实际结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
bash deploy/coder-candidate/r45/thesis/tests/r46_api/run.sh
# R46 v2 API PASS ...
# R46 W3 real Directory + W4 template compatibility PASS

python3 -B -m unittest discover -s deploy/coder-candidate/r45/thesis -p test_workflow.py
# Ran 9 tests OK

python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS same title across two years, selected year delivered once
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False
```

`run.sh` 现在包含 101 MiB 测试：非重复分片内容、100 个完整 1 MiB 分片加最后不足一块、9 位偏移（104857600 起）、错误乱序首片 409、init 重复续传、流式 complete、下载 SHA-256 与提交摘要一致、送审。

## 1. 大文件合片与上传恢复

- complete 按 `part-<数字偏移>` 解析数字并数值排序，不再依赖 glob 字符串序；验证每段从 0 连续、无缺口、每段长度、总长度等于声明 size、最后总 SHA-256。
- 同时接受八位/九位偏移文件名；新分片仍写 `%08d`，超过 8 位自然扩展。
- chunk 检查 owner、paper、version、当前 offset；乱序返回 409；同旧 offset 重试在对应 part 存在且长度一致时幂等返回当前 offset；超过声明大小返回 409 并移除分片。
- init 校验路径长度、绑定 owner/version，重复相同请求返回原 uploadId 和 offset；新增 `POST .../files/cancel` 取消上传。
- submit 扫描该论文当前 version 的所有剩余上传记录（包括 complete 失败/未完成）并拒绝送审；complete 成功才移除上传记录。
- complete 使用分片流式写入临时合并文件，校验后 rename/复制到文件存储，不把 101 MiB 整体拼接进 PHP 内存；下载使用 `StreamResponse`，导入使用授权 Nextcloud 节点 `fopen` 流。
- 移除外部 `rm`，使用 PHP 递归清理。

## 2. 撤权与改派

- `hasAccess`/`reviewAccess`/mine、详情、文件、分片、导出统一检查 active/student/teacher/admin、绑定、`canReview` 与状态；学生撤学生组后 mine 为空，初始化/续传/完成不再可用；教师撤组后旧会话 403；管理员不能自审。
- 旧 v1 `PageController::file` 只允许附件所有者或经 W3 profile 确认的归档管理员，不再对所有教师放行。
- 改派前要求 W3 `canAssignAdvisor(admin, student, advisor)`；服务缺失返回 503，未绑定/停用/自审返回 409，且不修改 revision；已 queued/archived 版本拒绝改派，避免改写已归档审核快照。
- 使用 W3 977de1d5 真实 Directory 与 W4 9d7df1c1 真实模板/JS/CSS 测试：未绑定改派 409，bind 后改派成功，原导师 403，新导师 200，撤教师组 403，撤学生组 mine 为空，恢复绑定/组后正常。

## 3. 缺项、失败与历史

- 缺项说明必须带具体键（数据/科研数据/data 或 代码/实验代码/code）和冒号后的具体原因；仅有“数据和代码不适用”或 notes 不通过。示例通过：`数据：理论研究未采集数据`、`代码：纯理论推导`。
- 仅论文材料 + 上述已解释缺项可送审；作者、已发表日期、未完成上传等仍校验。
- 失败记录 `v2_failure_root/<paperId>/v<version>.json` 与 queued 区分展示；摘要/版本匹配才显示失败；审批重试保留原编号，队列已有不同 manifest 返回 409，不重复发号；重试时间戳避免旧失败记录永久覆盖新尝试。
- 修订保留旧 version 文件与 snapshot；论文详情返回 `versions`；`GET /export?paperId=...&version=...` 可导出历史版本 ZIP；当前版本仍可导出。
- 归档失败/重试测试使用合成失败文件；真实 W1 回执由 361658d8 消费者生成。

## 4. 导出

- `POST /exports` 返回 `id,state,status,count,processed,downloadUrl,message,type`；完成状态只有实际文件生成后才为 `done`，失败/未配置明确返回或标记 failed。
- ledger/audit/files 生成真实 XLSX（OOXML ZIP）；`GET /exports/{id}/download` 限管理员下载；7 天清理 JSON、XLSX、ZIP、job/log 文件。
- `type=bundle` 后台执行配置的 `v2_bundle_command`，传入 job JSON；测试 worker 调用真实 W1 `export_versions` 对 W1 archive 的指定 `{paperId,version}` 生成受控目录，再打包为 ZIP；W4 统一使用 state/downloadUrl；不可用/失败有明确错误。
- 单篇 `GET /export?paperId=` 生成 metadata+文件 ZIP，支持历史 version。
- 部署作业要求：`v2_bundle_command` 为受信可执行命令（读取 job JSON、调用 W1 `export_versions`、原子写 `output` ZIP、失败非零退出）；`v2_archive_root` 指向 W1 受保护归档根；`v2_bundle_w1_source` 仅隔离测试提供 W1 源码路径，生产应由部署作业自备 W1 模块路径/环境；运行 UID 只需读归档、写临时输出，不需要现场写权限。本提交不写现场配置。

## 真实与模拟边界

- 临时 Nextcloud 34 + SQLite + 合成账号/附件；W3 977de1d5、W4 9d7df1c1、W1 361658d8 代码从中央提交只读取出到临时目录，不使用 stub 覆盖这些组合测试。
- `run_v2.py` 前半使用 W3/W4 测试替身；后半使用真实 W1 363... 消费者生成回执并生成 bundle；`run_w3_compat.py` 使用真实 W3/W4 代码。
- 101 MiB 为合成非重复内容，不是生产大文件性能验收；未接真实 NAS、生产 OIDC、真实 W1 failed 批次或现场备份。

## 中央 second.sh 结果

在本提交上执行：

```bash
W2_REF=$(git rev-parse HEAD) bash /home/jay1an/coder/development/scripts/review/r46/second.sh
```

结果：目录、私有草稿、浏览器、撤权绑定等检查执行；`FAIL submit` 来自固定旧 W4 发来的 `missingReasons[]="数据和代码不适用"` / notes-only（按本轮要求应拒绝，不是 W2 放宽条件）；随后旧脚本在 `p` 无 revision 时访问 `p['revision']` 触发 `KeyError`，脚本未完整跑完。该失败属于对方固定旧版本未修项，不把旧 UI 参数重新接受。新版 W4 需发送具体原因数组。

## 遗留风险/未完成

- 未运行真实 Chromium；浏览器联调使用中央固定脚本/对方记录，本轮只做真实 W3/W4 HTTP 权限与模板兼容。
- 真实 W4 第三轮 UI（reason 数组、bundle 进度、字段）未在本树联验；`second.sh` 固定旧版仍失败。
- W1 真实失败记录字段/重试未完整覆盖；bundle worker 的部署安装、独立进程退出码与真实 archive root 权限未现场验收。
- XLSX 为最小 OOXML，未用 Excel/LibreOffice 样式验收；101 MiB 性能/磁盘/内存未做生产容量测试。
- 旧 v1 附件权限仅代码修正，未用旧 v1 数据回归。

## 回退

`lab_papers.v2_enabled` 默认关闭；回退时关闭开关并保留旧 `data/lab_papers`、v2 论文/上传、队列、W1 archive/receipts 和历史版本，不删除、不迁移；移除/停用新增 v2 路由即可恢复旧版。旧 v1 写接口在 v2 开启时拒绝，关闭后恢复旧版。导出只读 W1 archive，不修改归档。
