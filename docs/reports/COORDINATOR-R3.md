# 第三轮统筹验收（2026-11-14，新加坡）

四位 worker 的报告和提交已直接读取，干净导入 `integration/review-round3`，现网与原分支未改。结论：上轮四项关键回归关闭，网页可供界面预览；存储自动开通、模板 gate 和资源账本仍有实际阻断，不能部署或宣称全流程通过。

## 收到的版本

| Worker | HEAD | 报告 |
| --- | --- | --- |
| W1 | `5bf9e57` | W1-R3.md |
| W2 | `3965eb9` | W2-R3.md |
| W3 | `68e5b06` | W3-R3.md |
| W4 | `dede1d5` | W4-R3.md |

八个提交合并后的原始 HEAD 为 `501819f`。各 worker 在报告中引用其他方旧版本的结论，以本次同分支复验为准。

## 已验证通过

- W1 执行器 **37** 项、存储 **55** 项，独立测试进程避开继承的 localhost HTTP 代理。
- W2 `go test -count=1 ./...`，包含真实用户态 PostgreSQL/schema 与 helper 子进程；`go vet` 通过。
- W3 自身 Go 测试、vet 通过；修复其测试脚本后，对同分支真实 W2+PG 的 **6** 项 HTTP 集成通过。这些集成主要是无 Home/未知 Workspace 的基础接口，不是允许创建与停止闭环。
- W4 锁文件离线安装、契约生成一致性、fixture、类型、**20** 项测试与生产构建全部通过。查看了成员与管理员截图；当前预览始终标记 fixture，未连接真实集群。
- 统筹重跑 R2 的官方 Cookie、未知 Workspace、绑定重试与超额拒绝四个历史探针，全部通过。新增真实 admit→binding→CPU decide 的合法路径通过。
- 通过真实 Lab API HTTP/PG 生成 18 份公开返回（含请求、批准、Grant、用户和审计），使用系统 Python 的完整 Draft 2020-12 JSON Schema 验证器校验，全部通过。可选字段缺失不一定被 schema 捕获；申请详情未映射 decision 的实际问题已单独小修。

## 实际失败与待修复

| 编号 | 实际证据 | 所属 |
| --- | --- | --- |
| R3-S1 | 管理员 POST Home 返回 202/PROVISIONING，但 storage_tasks 行数为 **0**；任务 ID 只有 Home 记录中存在 | W1（本轮接管后台队列） |
| R3-S2 | READY 回报缺 attempt/claim/UID/导出与 Ready 证据，只给正容量和任意 enforcement，仍返回 200/Ready | W1 |
| R3-L1 | 错误 owner/Namespace 与未绑定旧 UID 的 running observation，把当前预留兑现为 COMMITTED，返回 accepted | W2 |
| R3-L2 | 完全没有权威观察时，11 分钟计时仍把预留置 EXPIRED 并退账 | W2 |
| R3-L3 | Basic 的一次 GPU Grant 已获批并兑现后，同一实例 decide 变 APPROVAL_REQUIRED；次数用完被误当当前实例失效 | W2 |
| R3-L4 | Pending→stop→missing 仍为 RESERVED，旧 pending 行还会阻止清扫，形成永久占用 | W2/W3 |
| R3-L5 | 当前 UID 仍 running，回报另一个旧 UID missing 后，未带 fencing 的 released 请求却退掉当前占用 | W2/W3 |
| R3-R1 | Runtime 收到 released=false 仍删除持久 UID；释放正文仅 reason，没有实例 UID，后续无法可靠重试 | W3 |
| R3-T1 | helper 示例 contains 的第二参数是 list；真实 Terraform console 中 start/stop/delete 全为 false。统筹已小修，但主模板依然未接 gate | W3（主模板）/W2（helper） |

七项策略/存储失败与一项 Runtime 失败的可复现源码保存在 `scripts/review/*r3-regressions_test.go.txt`，临时编译文件已删除。日志保存在忽略的 `target/review-round3/`。它们是用户态 fake Coder/Kube 与真实 HTTP/PG 的证据，不是集群部署结果。

W1 的原 `w2-integration.sh` 在合并后实际失败：新 W2 正确要求 NamespaceReady，而脚本仍直接种 task、没有回报 NamespaceReady；不能回退约束来刷通测试。需改为真实公开开通→队列→执行器的流程。

其他明确部署缺口：W2 desired-state 仍硬编码 `lab-coder-pilot`；内部监听只绑回环且 Service/NetPol 不完整，其他 Pod 无法接；Home identity 未完整提供给模板；多实例 ephemeral-storage 与 Grant 额度投影需检验。Cookie 写请求缺 Origin/未配置仍宽松；`stop_running=true` 仅记审计却没有实际强停动作，应明确拒绝不支持功能。

## 统筹本次直接修订

拆分提交 `c8f60ec`，小修与两项公开接口行为回归提交 `bf7ace5`；均在评审分支，未合并 main。

1. 修复 helper/测试模板 contains 的标量参数；从实际修订源提取表达式运行，start=true，stop/delete=false。固定 coder 2.20.0 + external 2.3.4 离线 init/validate 通过。**不据此宣称主模板已经受控**。
2. 移除未使用的 Terraform URL/token 变量，helper 继续只从 provisioner 环境读内部配置。
3. 申请详情使用公开 requestView；Home 后端 `project-quota` 规范化为公开 `project_quota`，避免合法存储在网页显示 Unknown。
4. Runtime RBAC 补仅针对 `lab-runtime-provisioner` 的 bind 许可。未 apply，现场仍需验证。
5. 两方脚本补测试 CSRF 配置；W3 修正 fake Coder URL 解析；W1 不再 DROP 环境变量任意指定库，两脚本只清理自己成功创建的随机数据库。
6. 将存储后台函数、模型和 HTTP handler 原样拆到 W1 独占 `storage_tasks.go/storage.go`，不改变逻辑。拆分及小修后 W2 Go/真实 PG 测试、vet 再次通过。
7. 冻结下一轮最小证据字段与文件归属，见 `contracts/R4-EVIDENCE.md` 和两份机器 schema。公开 Portal v1.1 不变。

## 网页验收与下一步

统筹从集成目录构建的预览正在服务器回环 `127.0.0.1:4174`，访问/转发说明见 `docs/coordination/PORTAL-PREVIEW.md`。这仅供看界面与合成数据交互；Coder 连接、真实额度、审批执行与存储尚未通过全流程验收。

下一轮提示词在 `docs/coordination/workers/ROUND4.md`。W1 负责存储两端，W2 聚焦账本，W3 实际模板/运行证据，W4 修网页文案并接真实公开服务。最终联调必须使用统筹合成的新 producer ref，不能各自在旧基线证明拒绝路径就算闭环。

没有执行 root、Kubernetes 写、server dry-run、现网迁移、网关切换、NFS/配额写或服务发布。main 与原始快照保留。
