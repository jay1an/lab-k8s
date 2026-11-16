# 工程协作约定

## 开始工作

- **R10已批准的联合构建全部完成**：读 `docs/reports/COORDINATOR-R10.md`，定位 `coordination-round10-build-accepted-v1`。用户已装工具，普通用户隔离Buildah构建/导出四镜像全部exit0，OCI内容独立4/4，quota-helper静态编译且匹配冻结源码；最终 `/home/jay1an/coder/target-r10/build-20261116T155227Z`，58文件SUMS通过。原包不变、产品仍61ebbe4；不用再问安装/编译或重做worker任务。镜像未启动/导入集群，helper未执行，真实非root/只读根/部署/私有输入/Home硬配额/CPU-GPU-PTY-IDE仍未验收。下一现场窗口先准备真实输入/对象白名单/保数据回滚再确认范围，不把本次构建授权扩大到集群/库账号Secret/NFS/网关。四worker暂停，不新增。
- **R9E离线发布封装已验收关闭，转联合构建准备**：先读 `docs/reports/COORDINATOR-R9E.md`、`docs/coordination/JOINT-BUILD-R10.md`，定位 `coordination-round9-release-accepted-v1`，产品冻结61ebbe4。接受包 `/home/jay1an/coder/target-r9e/release-20261116T141825`：独立12/12、真实重建与发货Nginx9/9、新包再12/12均过；不重发下方旧W1修复，四worker暂停、不新增。打包器不自动校验输入SUMS，调用前必须独立校验（本轮已过）；最终容器/硬配额/集群未验收。下一步仅向用户确认安装Buildah/GCC、编译helper和隔离构建四镜像本地归档；批准前不root，批准构建也不含集群/导入/账号库/NFS/网关。旧11控制器0、9PV+9PVC保留；过期预览不恢复。
- **R9F成品基础12项通过，但实际重建/发货配置未过，仍仅原W1修封装**：读 `docs/reports/COORDINATOR-R9F.md` 和 `docs/coordination/workers/R9E-W1-executable-release.md`，定位`coordination-round9-execution-review-v1`，产品冻结61ebbe4不变。已合8305248至a44736a；当前包`/home/jay1an/coder/target-r9f/release-20261116T134342`12/12。实际执行打包器却丢6类manifest字段，README校验Python语法错误，context私写Nginx替换冻结配置使JS/JSON/health都返回首页。只修这三类实际执行问题，原binary/HTML/provider/存储依赖/挂载结构不返工，W2/W3/W4不派工、不新worker。原4320已TTL结束，现场/root/旧数据边界保持。
- **R9制品8过4未过，仍只原W1补发布封装**：读 `docs/reports/COORDINATOR-R9.md` 与 `docs/coordination/workers/R9F-W1-complete-package.md`，定位`coordination-round9-pack-review-v1`；产品冻结仍`coordination-round8-code-accepted-v1`/61ebbe4，不重开R8。实际包`/home/jay1an/coder/target-r9/release-4bc09d3-20261116T130510`：90hash/4binary/runtime/三provider离线/正式HTML与公开JSON均过；存储包缺共享脚本导致--help失败、四服务context/Dockerfile、公开ConfigMap挂载、实际packager/联合README缺失。只补这些可本机完成的封装，复用已验证制品；W2/W3/W4不派工，不新worker/分支，不代写产品。原cand-d0a92463f0/4320于2026-11-16 21:26:39 SGT按TTL关闭，handoff撤回/四端口不监听，不恢复旧演示。现场/旧数据/root边界保持。
- **R8代码修订验收通过，转R9发布制品准备**：产品`9d26f66`/报告点`1d8dbd3`，冻结`coordination-round8-code-accepted-v1`，先读 `docs/reports/COORDINATOR-R8B.md`。中央独立执行11/11、最终bundle4过0失败1待现场、full失败与旧PLAN无残留、文件hash/回滚均通过；W1/W2指定默认主流程/W3/W4旧修复任务关闭，不重派。当前仅原W1按 `docs/coordination/workers/R9-W1-release-pack.md` 准备最终同源码制品/镜像上下文/公开身份配置和准确联合命令；不新worker、不代写产品，不冒充OCI摘要。真实镜像/私有输入/DNS/TLS/NFS/集群通信仍待联合，代码验收不代表部署。旧平台退役保数据、4320依原21:26:39 SGT TTL，不执行现场写。
- **R8X指定主流程全过，最终bundle只剩原W3三项**：产品`2a42ba9`，定位`coordination-round8-bundle-review-v1`，读 `docs/reports/COORDINATOR-R8X.md` 和 `docs/coordination/workers/R8B-W3-bundle-closure.md`。独立11/18/21全过，W1/W2本轮主流程/W4暂停派工；新最终合流正例过，但已有Secret证据keys未验、早期bad source留旧stage-A/绿色PLAN、Policy8099缺网关允许规则仍失败。只修原W3这三项及同TLS-dir交接说明，不新worker、不代写产品。Coder到host HTTPS无显式443仅列需联合验证，不能忽略同节点例外误判丢包；W2可选source-root不在本次默认发布路径通过范围。现场未部署/未授权写，当前4320和原TTL保持，旧平台继续退役保数据。
- **R8P已合成；W1/W4暂停派工，仅W2/W3执行路径收尾**：产品`4364af1`，定位`coordination-round8-execution-review-v1`，读 `docs/reports/COORDINATOR-R8P.md`、`docs/coordination/workers/ROUND8-EXECUTION-FIXES.md`。原21/11、W1四项、阶段清旧SQL、真模板tar、Caddy路由/回滚已过；跨产物18项16过2失败，新执行/TLS/官方配置11项2过9失败。W2补--apply取值崩溃/固定工作树/带token跨origin/409，W3补官方signup/scope实效、CA/私钥验证/失败旧文件/最终Namespace+Secret引用及真实producer合流。统筹已合入本轮三方，不再等旧W1；新提示词R8X-W2/R8X-W3，不新增worker、不代修产品。旧服务退役保数据，当前4320和原TTL不动，不重做W4已过浏览器、不执行现场写。
- **R8J已合成；W4关闭，实际部署包仍待修**：产品点`c4ae6f5`，定位`coordination-round8-pack-review-v1`，先读 `docs/reports/COORDINATOR-R8J.md` 与 `docs/coordination/workers/ROUND8-PACK-FIXES.md`。旧21/11/5、新退出组件6项与新前端真实浏览器12项通过；W4本轮不返工。新17项跨产物检查3过14失败，涉及W1固定PG输出/plan-only、W2残留激活SQL/空模板/未接初始化、W3真实来源/镜像校验/最终OIDC/CA/同源路由和回滚观察者。只沿用原W1/W2先修，W3消费两者本次提交再合流，不用旧R8或全stub结论；统筹不代修产品、不新worker。本轮无现场写，旧平台继续退役保数据；4320仍保留旧正常身份预览至21:26:39 SGT，新W4前端只在独立QA上下文验证，未原地覆盖。下文R8J派四人及旧未通过项按本条更新。
- **R8F已合成，正常身份退出通过，当前只做R8J收尾**：产品点e637196，定位`coordination-round8-joint-review-v1`，读 `docs/reports/COORDINATOR-R8F.md` 与 `docs/coordination/workers/ROUND8-JOINT.md`。旧21项/配置5项/前端25项及新4320成员管理员正常退出10项通过；W2与W4交接时间差由统筹直接用实际logout.json静态公开配置合流解决，不再派旧OIDC任务。实际部署包尚缺，新增存储/阶段/准入覆盖反例8项及W4旧marker+API503误报1项待定点修；原四worker继续，不新分支/worker、不代写产品。当前cand-d0a92463f0/4320至2026-11-16 21:26:39 SGT，预览2949548；原4302已到期。最终PG/IdP/入口命名由ROUND8-JOINT统一，worker仍无现场写权限，旧平台继续退役保数据。
- **R8四方已合成，统筹验收未通过**：产品点`f0602b0`，定位`coordination-round8-review-v1`，先读 `docs/reports/COORDINATOR-R8.md` 及 `docs/coordination/workers/ROUND8-FIXES.md`。W1包自校验/前端24项与类型过，但W2缺必要Secret接线、阶段循环/OIDC-only/IdP退出，W3范围校验/最终bundle/回滚顺序未过，W4退出页无条件成功；真实浏览器确认Coder撤会话但IdP拒回跳且重登免密。沿用原W1–W4，W2优先交新候选和阶段输入，W4真实退出等新handoff，W1/W3可并行补生成器，统筹后合流定最终ref；不新worker/分支、不代修产品，不重跑R6/R7，现场部署仍未授权。退役状态按下一条保留。
- **旧部署已按用户本次确认退役**：先读 `docs/reports/COORDINATOR-LEGACY-RETIREMENT.md`。2026-11-16统筹已将旧Coder/旧门户/旧遥测等11控制器缩至0、暂停旧备份CronJob，停止历史本机预览/旧4299；18个PV/PVC、NFS、源码/归档、19个本机库及当前4302候选保留。旧库已备份并实际恢复验证；校验目录超过旧Coder Pod的64Mi临时卷导致其重建，恢复旧版须用备份/运行包，不能盲目scale up。用户此次明确授权仅用于这次退役；worker不因此取得部署/删数据/root权限。下文历史“旧平台/4190保持运行”口径被本条覆盖，不自动重启旧入口。R8任务继续，用新基线盘点。
- **R8真实集群隔离试点准备，追加单一OIDC与退出**：原W1/W2/W3按 `docs/coordination/workers/ROUND8-CLUSTER-PILOT.md` 继续准备；用户指出只用OIDC且门户缺退出，已追加 `R8-W4-login-logout.md` 给原W4，并补W2认证/IdP退出及W3接线依赖，不新增worker/分支。用户暂缓门户接管Coder，但统一登录/完整退出须做；首轮仍从Coder受控模板创建，门户申请审批/读取。最新只读现场3节点Ready、两计算节点各GPU allocatable=2，无本项目Policy/Runtime部署、无validating webhook/StorageClass；新准入配额尚未生效。R7本机身份已通过，不重跑旧矩阵；共同ref含W4、产物/有限准入/新Home/分阶段保数据操作包准备好后，再与用户联合现场执行。root/集群写/server-dry-run/真实库/已有Keycloak/NFS/网关等边界保持。
- **当前R6：用户已要求继续，进入官方候选准备**，基线 `coordination-round6-v1`，先读 `docs/coordination/workers/ROUND6.md` 和对应 `R6-W<n>-*.md`。沿用W1–W4，准备可重建产物、官方鉴权兼容、隔离候选与中文发布包，不是重跑R5修复。2026-11-14已只读确认3节点Ready、4张T4、旧Coder/PG仍emptyDir，另有lab-portal/Keycloak/operator等现有服务，不能覆盖。盘点见 `docs/coordination/CANDIDATE-PREP-R6.md`。统筹只指导/验收，实现由worker完成；root、任何集群写、真实DB恢复/部署/切流仍留联合验收。
- **最新阶段：R5本机集成验收已通过**，见 `docs/reports/COORDINATOR-R5J.md`，定位 `coordination-round5-integrated-v1`。原24项、3个数字边界、模块Go/PG/vet、前端44项、实际LiveApi原9项及新增8项（健康/部分故障各一轮）通过。当前进入用户中文网页联合验收，4190为实际Lab API/独立测试库，最上游Kube/Coder仍模拟，不能当现网或真实PTY/IDE通过。原worker修订已完成，不重发下方历史任务；UI微调及用户意见集中在 `docs/coordination/PORTAL-REVIEW-R5.md`，再给W4。root/现场边界不变。
- 用户最新技术路线见 `docs/coordination/ADR-002-OFFICIAL-CODER.md`：官方 Coder 成品、公开 API、可信模板和独立 Lab API/Portal，不改上游 Coder Go/React，不依赖旧 bridge。第四轮 worker 已交付并由统筹集成，当前现状见 `docs/reports/COORDINATOR-R4.md`，定位标签 `coordination-round4-integrated-v1`。下一阶段先用户界面验收和官方候选准备，不自动重跑旧提示词。接口仍为 `contracts/FREEZE-v1.1.md`、`contracts/R4-EVIDENCE.md` 与公开 Portal v1.1；试点不同 build/改规格先停止并确认释放，不能提前退还运行中占用。
- 用户最新派工见 `docs/coordination/workers/ROUND5.md`：沿用 W1–W4，实现中文 Lab Portal、全部节点/逐卡资源和本人工作区原生连接；统筹负责指导/审查/验收，实现由 worker 完成，不自行新增 worker/子代理。第五轮基线 `coordination-round5-v1`；只读扩展开发契约 `contracts/R5-RESOURCES-ACCESS.md` 与 `contracts/portal-resources-access.v1.2.openapi.json`。v1.1 原接口继续冻结，新功能尚未验收。中文要求覆盖旧文档/提示词的英文 UI 要求；GPU 等级只作显示标签，硬件型号/单卡显存/数量独立可见，已有权限检查不能放开。
- 当前四方 R5 已合成但**未通过统筹验收**，见 `docs/reports/COORDINATOR-R5.md`。修订从 `coordination-round5-review-v1` 开始，先读 `docs/coordination/workers/ROUND5-FIXES.md` 和对应 `R5F-W<n>-*.md`；仍沿用原四个 worker，统筹不代修产品。现有模块测试/前端构建通过不等于 24 个新增验收场景通过；W2 须完成真正 W3/生产配置接线，不能继续交未注入 provider。中文 4185 仅演示数据，原 4182 本次探测未响应，不代表可用的新功能。
- 最新复验见 `docs/reports/COORDINATOR-R5F.md`：四方修订已合成，**原 24 项已全部通过**，但真实 Resources→Policy→实际 LiveApi 的健康资源路径仍503，另有非整毫核CPU、cursor错误映射及非法数字零值问题。当前从 `coordination-round5-joint-review-v1` 按 `docs/coordination/workers/ROUND5-JOINT.md` 补 W1/W2，W4做共同客户端与“连接服务在线”文案；W3本机修订通过、暂不返工，真实原生连接仍待现场。不要重发旧四人任务或将本标签当上线通过。
- 本轮多人协作先读 `docs/coordination/PLAN.md`、`docs/coordination/CONTRACT.md` 和分配给自己的 worker 提示词。只改自己负责的目录；共用集成文件交由统筹修改。
- 用户补充约束：root、宿主机管理与集群管理写操作留给用户和统筹联合验收时执行。worker 不运行 sudo/su、申请 root 凭据或变更现网；遇到这类步骤按 `docs/coordination/PRIVILEGED-OPERATIONS.md` 交付操作方案与待验收项。
- 先阅读 `docs/STATUS.md`、`CONTRIBUTING.md` 及任务涉及的 Coder、存储或控制面手册。
- 检查当前分支、工作区改动和任务依赖。保留用户及其他任务尚未提交的改动。
- 以本仓库为源码入口。服务器运行版本化构建产物，服务器修复须回填源码和部署配置。

## 架构约束

- Coder 提供用户入口和工作区生命周期。Terraform 模板、部署脚本及固定上游版本的改动位于 `deploy/coder-pilot/`。
- 个人卷和权限按不可变 Coder 账号 ID 绑定。用户名只用于显示、工作区 URL 和 Pod 内 home 路径。校验资源所有权，服务端确定用户绑定。
- 停止或重建工作区时保留个人 PVC。公共数据和模型以只读方式共享。NFS 后端执行容量硬限制，未分配个人卷的账号无法启动工作区。
- 工作区网络使用随工作区管理的服务名；跨账号访问受 Calico 策略约束。普通工作区调度到计算节点，禁用 privileged、宿主 Docker socket 和任意 hostPath。
- 集群地址、磁盘路径、用户私有目录、凭据和镜像版本通过配置或部署参数提供。Git 不接收私钥、密码、Token、kubeconfig、实际数据库备份、训练数据和镜像归档。

## 实现与交付

- 使用功能分支。根据改动运行 Go 测试、前端类型和单元检查、Terraform 格式及校验。当前统筹环境与集群均为 Linux amd64；归档中的历史工具可能为 Mac arm64，使用前核对架构，不能直接执行错误架构产物。
- 只有用户要求并行任务时才拆出额外会话或代理。并行会话使用独立 worktree / 分支。
- 集群级存储、证书、RBAC、数据库和网关统一集成。部署前生成可审阅的清单、镜像版本及回滚办法，按用户已授权的范围执行。
- 拉取镜像前盘点现有 OCI 资产和目标节点缓存，按 digest 与架构复用，仅补齐缺项。
- 完成后更新 `docs/STATUS.md`，记录实现、实际验证和未解决事项。
- 收到R8任务的原W1/W2/W3/W4分别写 `docs/reports/W1-R8.md`、`W2-R8.md`、`W3-R8.md`、`W4-R8.md`，保留历史报告；统筹验收后统一更新 `docs/STATUS.md`。涉及真实数据库、存储或集群的现场变更仍留到用户和统筹联合验收。
