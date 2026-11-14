# 工程协作约定

## 开始工作

- **当前R6验收未通过，进入R6F修订**：四方代码已合成，见 `docs/reports/COORDINATOR-R6.md`。原功能回归通过，但候选运行包、Policy配置/恢复、官方wildcard/网络和nginx路径存在复现缺陷（25项候选检查2通过/23失败）。继续原四位worker，从 `coordination-round6-review-v1` 按 `docs/coordination/workers/ROUND6-FIXES.md` 及对应 `R6F-W<n>-*.md` 修订；共享参数以该文件为准。统筹已实测普通账号受限read token可生成，不能将Premium service_account限制误报为必须付费/全权限。用户已明确新设/重置必须支持5位，优先按 `docs/coordination/AUTH-FIVE-CHAR-OPTIONS.md` 评估独立IdP+官方OIDC；W2追加 `R6F-W2-five-character-auth-evaluation.md`，不自动改上游或现有Keycloak。统筹只合成/验收/指导，不代写修复；root、集群写/server dry-run、真实恢复/部署/网关等仍留联合验收。下方旧轮次说明保留历史，不能重跑。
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
- 当前worker将修订状态和验证先写入自己的 `docs/reports/W<n>-R6F.md`，保留原R6报告；统筹验收后统一更新 `docs/STATUS.md`。涉及数据库、存储或集群的现场变更仍留到用户和统筹联合验收。
