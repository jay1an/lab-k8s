# W2 R46 第二轮 · 权限、审批、档案状态和工作流修复

源码提交：`07dc4c89`。起点 `4e01e8c0`。只改 `deploy/coder-candidate/r45/thesis` 及自己的报告；未改 W3/W4/W1 源码，未写中央。

## 复跑命令与结果

```bash
cd /home/jay1an/coder/worktrees/w2-round6-auth-evidence
bash deploy/coder-candidate/r45/thesis/tests/r46_api/run.sh
# R46 v2 API PASS (chunk/resume/submit/return/revise/reassign/approve/queue/receipt/export)
# R46 W3 real Directory + W4 template compatibility PASS

python3 -B -m unittest discover -s deploy/coder-candidate/r45/thesis -p test_workflow.py
# Ran 9 tests OK

python3 -B /home/jay1an/coder/development/scripts/review/r45/cloud-paper-web.py
# PASS same title across two years, selected year delivered once
# Revoked student still sees submissions: False
# Requeued after watcher consumed delivery: False
```

`run.sh` 包含两个隔离测试：
- `run_v2.py`：使用中央缓存的临时 Nextcloud 34，配置显式 `v2_enabled`，注入 W3/W4 替身；测试后段又从中央 `git show` 取出 **W1 2abf57e3** 的真实 `paper_archive` 代码，对本轮队列执行 `--cycle` 生成真实回执，不再手写回执。
- `run_w3_compat.py`：从中央 `git show` 读取 **W3 1ddd4b46** 的真实 `Identity/Directory.php`、`IdentityException.php` 和 **W4 b7a6ff80** 的真实 `templates/workspace.php`、`js/r46/workspace.js`、`css/r46/workspace.css` 到临时应用，验证真实 W3/W4 组合下的登记、草稿隐藏、导师撤权、详情权限和 `/directory`。

## 权限与状态修复

- 服务端 `hasAccess` / `reviewAccess` 统一检查当前 profile 的 `active/student/teacher/admin`、绑定、`canReview` 和对象状态：
  - 学生被移除学生组后失去列表/详情/文件/下载；
  - 教师被移除教师组后旧会话立即失去详情、文件和审核；
  - 导师不能看未送审草稿、退回后的新修订草稿；只能看已送审状态；
  - 管理员可查档、改派，但禁止自审；`/me` 实时返回当前能力。
- 旧 v1 `PageController::file` 不再对所有教师放行：仅附件 owner 或经 W3 profile 确认的归档管理员可读。
- 显式 `lab_papers.v2_enabled` 配置默认关闭：关闭时 v2 API/workspace 不可用；旧 v1 页面保留；旧 v1 写接口在 v2 打开时拒绝，不能绕开新授权。不能通过 Directory 类或模板文件存在与否自动启用 v2。
- `ownerEdit` 返回类型改为 `array|JSONResponse`；所有写操作按 paper 加锁并重读 revision/状态；审批与编辑冲突不会把已有不同队列当成功；队列已有不同 manifest 返回 409。
- 修订支持 `returned` 和已归档（有效回执）记录：归档后修订生成新 version、保留原 number/archiveYear/旧版本，不再只有 returned 可修订。
- 送审重新读取当前 owner/advisor profile 和绑定；校验作者非空、已发表需有效发表日期、缺少科研数据/代码需说明原因、不能有未完成上传；空模板目录和 missingReasons 进入提交/归档清单。
- 创建/保存兼容 W4 的 `advisor`/`advisorUid` 字符串与 `authors` 字符串/数组；`/assign` 使用 `studentUid`、`advisorUids`、`reason`。
- `/me.capabilities` 增加 `create, review, manage, directory, export`；`/directory` 优先调用 W3 `directoryPage`，旧 W3 则兼容 `people`/profile/advisors。
- 旧 v1 写接口在新 v2 开关打开时拒绝；旧 v1 数据、旧回执读取不迁移。

## 回执、队列与流式

- 回执校验兼容 W1 的微秒 `+00:00` 和整秒 `Z`；严格校验 schema、paperId、version、number、manifestSha256、archivedAt 时区、fileCount、totalBytes；文件描述/摘要、编号和队列 manifest 不符时保持未归档。
- 读取受保护的 `v2_failure_root/<paperId>/v<version>.json` 失败记录并映射页面状态 `failed`，只有身份/版本/manifest 摘要匹配才显示，允许重新确认重试；不写回执、不改 W1 文件。
- 审批使用 Asia/Singapore 首年；manifest 保存元数据、目录/缺项说明；重复确认同一版本幂等，不重复投递。
- 分片上传绑定 owner/paper/version；init 重复请求返回同一 uploadId 和 offset；chunk 校验 offset、流式写入；complete 流式合并校验大小和 SHA-256；导出/下载使用 `StreamResponse`/流式读取；导入使用已授权 Nextcloud 节点的流式 `fopen`；移除了外部 `rm` 命令。
- 保留旧 v1 路径与回执读取；`v2_enabled` 关闭时旧版行为不变。

## 导出与通知

- `/api/v2/export` 生成真实 XLSX（ZIP/XML 结构）：台账、审核清单、文件清单；`?paperId=` 生成单篇 ZIP（metadata + 文件）。
- `/api/v2/exports` 先实际写出 XLSX 后才标记 `state=done`；`/api/v2/exports/{id}/download` 受管理员权限下载；7 天到期清理台账和文件；未授权用户不能导出。
- 退回写入论文 `notifications` 和 history；未外部发送（无邮件/Nextcloud 通知中心）。

## 真实与模拟边界

- 临时 Nextcloud 34、SQLite、本地账号、合成附件都是隔离环境；W3/W4/W1 代码通过中央提交只读取出到临时目录，不覆盖真实实现。
- `run_v2.py` 使用 W3/W4 替身；`run_w3_compat.py` 使用真实 W3 1ddd4b46 和真实 W4 b7a6ff80 模板/资源。
- W1 使用真实 2abf57e3 队列消费者生成回执；失败记录测试使用合成失败 JSON，未产生真实 W1 failed 批次。
- 未启动浏览器；本轮只验证真实 W4 模板加载/令牌和真实 W3 身份接口，未验证真实浏览器交互。

## 未完成项/差异

- W3 1ddd4b46 尚无 `directoryPage`；`/directory` 已兼容其 `people`，待 W3 第二轮实现 `directoryPage` 后可切换。
- 未验证真实 W1 `failures/` 产物的全部字段和重试语义；当前支持匹配 schema/paper/version/manifest 的失败记录。
- 内存上限低于文件大小的强制测试未执行；代码已移除整文件拼接和外部 `rm`，但真实超大文件性能未测。
- XLSX 为最小 OOXML 结构，未验证 Excel/LibreOffice 样式兼容；单篇 ZIP 与异步导出已生成并可下载。
- 旧 v1 附件权限仅代码修正，未用旧 v1 数据回归测试。
- 未接真实 NAS、现场凭据、真实 W1 部署路径或生产备份。

## 合流依赖与回退

- 合流顺序：W3 Identity（含 directoryPage 时可用新接口）→ W1 真实队列消费者 → W2（本提交）→ W4 模板。
- `v2_enabled` 默认关；关闭或回退时停用 v2，保留旧 `data/lab_papers`、v2 数据、队列和旧回执，不删文件、不迁移历史；移除新增路由/开关即可恢复旧版入口。旧 v1 写入在开关开启时被拒绝，回退关闭开关后恢复旧版。
