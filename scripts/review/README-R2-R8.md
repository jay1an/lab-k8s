> 历史文档，仅用于追溯早期实现。开发前请先读[当前说明](README.md)。

# R2 统筹探针

## 当前R8定点验收

最新合成R8F见`docs/reports/COORDINATOR-R8F.md`：原输入探针21/21、配置5/5、前端25项与
真实身份退出10项通过。已适配W3的新bundle接口/合法登记的来源fixture，缺Secret负例
显式移除必要输入，没降低原拒绝要求。下面R8初次失败计数是历史。

新`r8f-readiness-probes.py`仅离线，覆盖库/Home输入、阶段激活和有效准入覆盖，当前3/11
通过；实际根目录/集群未写。`r8f-identity-integration.py`只使用W2真实logout.json的公开
字段构建Portal，并读原handoff监控TTL，不修改/复制handoff或改IdP；留独立预览供看页面。

R8浏览器脚本现支持IdP中文确认，显式REVIEW_ADMIN_LOGOUT=true做管理员完整退出，
REVIEW_UNKNOWN_SESSION=true复现“另一标签登录后旧标记遇API503”的已确认反例。
远端浏览器没转发新端口时，可在已确认旧4302空闲/过期且原SSH转发仍在的条件下，
REVIEW_BRIDGE_PORT=4302仅给本次context用受限代理（只到本次Portal/IdP HTTP origin，
拒绝CONNECT/外部目标，最长6分钟/结束即关闭），不改变系统或用户既有context设置。
它是传输适配，不是正式路由/TLS验收。只凭新10/10正常run不能覆盖新增API错误反例。

`r8-pilot-input-probes.py`只做合成配置、离线kustomize/渲染与登记反例，不访问集群API或库；
`r8-logout-config-probes.cjs`用现有esbuild评估提交的退出配置逻辑，不联网。
当前分别8/21、2/5通过，未满足场景见`COORDINATOR-R8.md`，不能按旧单元全绿判部署就绪。

`r8-auth-browser-review.cjs`默认只读保留4302候选的私有handoff/fixtures，创建/关闭自己的
两个隔离浏览器context，在填密码前核实精确IdP来源，不读用户既有标签页。可显式传入
HANDOFF/FIXTURES/IDENTITY_BASE复验新候选，仍须权限/schema/有效期/来源匹配。需要现有
CDP及puppeteer；默认节点路径与此前R7相同。实际新登录/注销只用本次合成账号，不接真实库。
当前完整run 4/7通过：IdP退出、再次输入密码和静态退出页判据未过。不能用故障mock代替整链。

证据均写新私有`target/review-round8/`。旧候选过期后不要读旧路径冒充就绪；不重启已退役
4190/旧平台，不重跑下面历史矩阵。JS用现有Node22，修订接口可适配调用但保留行为要求。

以下为历史。

`policy-r2-regressions_test.go.txt` 是在 R2 真实 HTTP/PostgreSQL 测试环境中执行的临时探针源码。保存为 `.txt` 避免把已知失败的历史证据自动编译进服务。

复现位置为 `services/lab-policy/internal/httpapi/`，使用该目录 R2 测试中的 `newEnv`、`readyHome` 等辅助代码；设置独立测试 PostgreSQL DSN 后，可临时复制为 Go 测试文件并只运行 `TestCoordinatorR2`。不要连接现网数据库。已确认 Cookie、未知绑定、绑定重试、超额四项失败，输出见统筹报告。

`TestCoordinatorR2ExactQuotaDecision` 当时通过，但未注册可信 binding，且 R2 Allow 字段错误掩盖了拒绝原因，因此不是可靠的额度正确性证明。W2 将它转为正式回归时，必须先通过 admit+binding，核验非空约束和账本，补重复准入不会再扣同一预留的断言；不能原封不动保留其成功条件。

这些探针只覆盖已经发现的问题，不是完整验收套件。R3 应将修复后的正式回归写回服务测试，并验证冻结公共 DTO、CSRF、生命周期与真实跨服务流程。

## R3 增补证据

`policy-r3-regressions_test.go.txt` 用于 Lab Policy 的 httpapi_test 包，`runtime-r3-regressions_test.go.txt` 用于 Runtime 的 controller 包。临时复制为测试文件后，分别运行 TestCoordinatorR3；仍只连接隔离测试 PostgreSQL。原文件保存统筹执行时的状态，不自动编译进正常套件。

策略源码含一个公开响应导出辅助测试，需设置 COORDINATOR_R3_EXPORT 到自己的 target JSON 路径；它不是失败回归，转正式测试时不要保留对该环境变量的强依赖。其余七项失败与一个合法 CPU 成功覆盖见 COORDINATOR-R3.md。Runtime 探针复现 false 释放确认丢失 UID 与未带对象 fencing。

W1 负责把 Home 队列/回执探针转为自己的新 storage 测试；W2 负责策略/账本证据链；W3 负责 Runtime 回归。不要只把探针改成断言当前错误行为，也不要复制全部源码造成共用 helper 重名。语义以 contracts/R4-EVIDENCE.md 为准。

## 当前可重复联调（R4 集成）

R2/R3 的 `.txt` 是历史证据，接口签名已演进，不保证直接复制到当前源码可编译。当前正式回归在各服务测试中；运行 `LAB_REVIEW_RUNTIME=1 sh services/lab-storage/scripts/w2-integration.sh` 可复验真实 Policy/PG/helper/Runner/Runtime 的本机链路。脚本只用新建随机测试库和私有临时目录；Coder/Kube/内核配额明确是 fake，不能据此声称真实集群通过。

`run-storage-fixture.py` 只供该受控测试调用，不是生产执行入口。模板行为检查在 `deploy/coder-pilot/workspace/tests/gate.tftest.hcl`，使用三个 mock provider，无需也不会访问集群。结果与限制见 COORDINATOR-R4.md。

## R5 统筹验收探针

`resources-r5-regressions_test.go.txt`（9 项）、`policy-r5-regressions_test.go.txt`（5 项）、`coderaccess-r5-regressions_test.go.txt`（5 项）、`portal-r5-regressions.test.tsx.txt`（5 项）为新功能的 24 个验收场景。首次对 `1fd6b8a` 执行全部失败；这些是尚未满足的行为要求，不能当通过证据，也不等于 24 个独立缺陷。

运行 `python3 scripts/review/run-r5-probes.py`；可用 `--section resources|policy|portal` 单独复现。需要现有 Go/Node 与 Portal 依赖，**不需要 root、真实 Kubernetes/Coder 或数据库**。脚本只临时创建特定测试文件，拒绝覆盖已有文件，退出后删除本次创建的文件；完整日志留在忽略的 `target/review-round5/`。`.txt` 不进入常规编译，所以原 worker 测试可以全部通过而验收仍失败。

探针涵盖常见纳核 CPU、sidecar/init 与 resize requests、既有采集器的大小写、过期/部分/非法数据、公共 DTO 必填/数值、应用子域接线、凭据重定向、原生应用健康与规范 URL、页面过期/401/停止后的旧数据、分页与重试。规范子域测试要求遵从上游 `subdomain_name`，不表示已证实所有手工四段别名都会 404；具体原生 URL 仍须现场验收。

修订任务见 `docs/coordination/workers/ROUND5-FIXES.md`。worker 可将场景转为正式回归；重构辅助函数或新增受控域名配置后按新接口适配测试，但不能削弱断言、把错误行为改成预期或只为了通过而给生产装测试 provider。

## R5F 共同链路

四方修订合成点 `f68492e` 已通过上面原24项，但它们不足以证明实际 producer/consumer 兼容。新增 `python3 scripts/review/r5-cross-service.py` 编译并启动**实际 Resources/Policy 二进制、生产 reader 与实际 LiveApi**，只将最上游 Kubernetes/Coder 用 localhost HTTP 模拟。使用既有用户态 PG 55432 的随机新库，结束清理自身数据库/进程；不需要 root 或集群，也不改变其他预览。它使用本机现有 Go/Node/PG 工具路径，修改复用时保留“只连接指定回环测试库”的边界。

当前该脚本退出1：健康资源503（W1全局GPU fresh缺时间）、非法cursor503应400、`123456789n` 未按124m读取；workspace/connection、跨owner404、匿名401、停止后无ready和部分来源降级通过。日志/JSON在忽略的 `target/review-round5/cross-service/`。修复后需要所有应成功/拒绝的场景一致，不能仅观察脚本有一行200。实际 LiveApi 在正常和部分故障两种状态均执行。

`policy-r5f-boundaries_test.go.txt` 是另三项结构边界：null数字、空allocated对象、null卡数不得在Go DTO里成为已知0。临时复制到 `services/lab-policy/internal/httpapi/coordinator_r5f_boundary_test.go`，运行 `go test -run TestCoordinatorR5F -v ./internal/httpapi` 后删除本次临时文件；它不依赖 PG。当前三项失败，旧24项仍全过。

临时插入探针会改变模块文件列表，**不能与同一模块的普通test/vet/typecheck同时运行**。修订与现场限制见 `docs/coordination/workers/ROUND5-JOINT.md` 和 `docs/reports/COORDINATOR-R5F.md`。

## R5J 当前通过与评审入口

在合成点 `287a685`，原24项、R5F数字边界和 `r5-cross-service.py` 均通过。运行 `python3 scripts/review/r5-cross-service.py --portal-tests` 可在同一套真实服务/隔离新库上显式执行原v1.1的9项，以及v1.2的8项（健康与部分来源故障分别运行）。foreign/stopped fixture及三类会话已配置，避免条件性早退；资源池仅在本脚本创建的随机测试库显式seed，不修改生产默认值。

加 `--serve --port 4190`：所有检查成功后构建并保留中文评审页、实际API和测试库；Gateway只绑定回环，VITE评审标识启用，链接域名使用review.invalid，避免误开现网。SIGTERM/SIGINT退出会清理自身进程/随机库；其他服务不受影响。端口被占用时换空闲端口，绝不关闭别人服务。该模式保持运行，因此不是等待它返回退出0才可验收；日志的全部检查为0且输出 `REVIEW_PORTAL_READY` 表示已就绪。

具体证据见 `docs/reports/COORDINATOR-R5J.md`，用户入口见 `docs/coordination/PORTAL-PREVIEW.md`。真实官方Coder/集群/PTY/IDE/配额/NAS仍未现场验证，HTTP模拟不能替代。界面反馈合并给W4，不重复派发历史后台任务。
