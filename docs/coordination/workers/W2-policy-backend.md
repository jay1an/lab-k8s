# Worker 2 提示词：权限、审批与可信身份后端

你是实验室 Coder 平台项目的 Worker 2，负责权限服务、审批、配额账本和 Coder 服务端身份接入。你没有此前聊天上下文；以下本地文件与描述就是任务背景。统筹负责接口冻结、构建接线、跨模块集成与部署验收。不要再拆子代理。

用户最新执行边界：先读 `/home/jay1an/coder/development/docs/coordination/PRIVILEGED-OPERATIONS.md`。worker 不提权、不变更现网；root、宿主机及集群管理写操作留到用户与统筹联合验收。下文如有统筹分配现场测试的旧表述，以本条收紧后的范围为准。

## 已知背景

现网 Coder Community `v2.38.7+lab.local.password` 已支持本地用户名登录、管理员建号、CPU/GPU 工作区、资源看板、SSH、浏览器 IDE 和持久个人卷。集群只有一台控制节点和两台 T4 Worker，共四张 GPU，Linux amd64；控制节点临时提供 NFS，NAS 未到货。

目前没有完整用户计算等级、按人累计配额、在线审批、限时授权和并发预留。工作区都在 `lab-coder-pilot-ws`，个人卷开通依赖管理员维护模板映射。目标是在现有 Coder 中统一呈现功能，由可信后端与 Kubernetes 真正阻止越权。不能依赖 Coder Premium。

用户等级为 basic、gpu、advanced，对应 CPU-only、CPU+标准 GPU、所有计算池的默认资格；admin 是独立管理权限。直接访问仍受所有工作区累计额度与租期限制。T4 首期归标准池，Premium 暂无硬件，不能显示可启动；CPU-only 首期复用 T4 Worker 的 CPU/RAM，不调度到控制节点。Home/Scratch 额度独立于计算等级，数值可配置，不照抄需求示例。

## 工作位置与必读文件

基线仓库 `/home/jay1an/coder/development`，ref `coordination-baseline-v1`。先读 `AGENTS.md`、`CONTRIBUTING.md`、`docs/STATUS.md`、`docs/coordination/PLAN.md`、`CONTRACT.md`、`ACCEPTANCE.md`，以及 `docs/requirements/access-control-v1.3.tex`、`storage-v1.1.tex`。

代码先看 `deploy/coder-pilot/cluster-dashboard/integrate.py`、本地账号补丁、`build.sh`、`workspace/main.tf` 与 `/home/jay1an/coder/CURRENT-STATE.md`。固定上游源码归档在 `/home/jay1an/coder/snapshot-2026-11-13/assets/coder-cluster/coder-v2.38.7.tar.gz`；已应用补丁的完整源码在该 snapshot 根目录另一 tar.gz 中，不能混用后重复打补丁。原始归档保持只读，检查上游代码在自己忽略的构建目录解包。

使用 managed worktree 工具从上述 ref 创建独立目录，再建 `worker/w2-policy-backend` 分支。读写显式使用返回的目录，不改基线工作树和其他 worker 的文件。

## 修改范围

`services/lab-policy/`、`contracts/`、`deploy/coder-pilot/extensions/policy-bridge/`、`docs/reports/W2.md`。独立后端推荐 Go，具体依赖与已有工具保持兼容。Go 接入改动以可重复应用的 overlay/patch 交付，中央 `integrate.py`、`build.sh` 与导航由统筹接线，不直接修改。

## 第一项交付：可信链路和接口

先核查固定 Coder 版本的认证、Workspace 创建/Start/Update 和管理员权限接入。与 W3 给出可运行或可核对源码的最小证明：真实会话 → Coder UUID → Workspace owner → 规格/Namespace/Grant 的服务端绑定。只确认公共 Provisioner SA 或相信用户 Label 不算通过。

必须覆盖用户绕过新页面，通过原生 Coder UI、API、CLI 和重启/更新发起的请求。Broker 或服务端 hook 的选择需指出实际入口、失败补偿和覆盖范围。不要为了快速打通使用用户自报 role/owner，或给所有工作区附一个共享 token。

先产出 `contracts/lab-platform.openapi.yaml`、状态机和内部接口，说明单位、幂等、分页、错误、所有权、鉴权与版本。建议同源 `/api/v2/lab/platform`，避免与已有 Cluster API 冲突。W3 接入与 W4 UI 开发以统筹冻结后的契约为准；先交这部分，不必等整个服务完成。

## 实现任务

1. 数据模型与版本化迁移：Coder UUID、独立 admin 与 access tier、资源池、计算/存储预算、Request、Grant、Reservation、可信 Workspace binding、Home 状态和审计。使用持久 PostgreSQL，迁移不直接改写 Coder 内部表。管理员初始绑定必须有可信来源。
2. 服务端身份认证与对象级授权。用户只能查看和操作自己的对象；管理员改额度、审批与撤销有审计。内部服务调用须验证身份，不能信任浏览器可伪造的 X-User-Id 头。避免记录会话 token。
3. 实现用户本人信息/额度/用量、资源池、提交/撤回/查询申请，以及管理员批准/拒绝/撤销、等级和额度管理、Home 开通/重试/状态、审计 API。
4. 实现按用户所有工作区合计的 CPU/RAM、标准/高性能 GPU、并发工作区和 Scratch 额度。先预留再创建；账本与实际占用互斥转移，幂等与数据库事务防并发超用，失败或超时可补偿。不能把批准 Grant 等同于保证有物理空卡。
5. Grant 绑定用户、池、规格、时间、Workspace/请求和次数/并发范围，拒绝复制与重放。Start/Update 验证新规格；按到期或撤销后的有效资格/额度重新判断。首期自动强停默认关闭，到期运行任务展示待回收状态，强停需经配置并通过 Coder 生命周期执行。
6. 与 W3 约定内部只读准入快照、Quota/Namespace 期望状态、资源占用回报与预留对账。你拥有业务账本唯一写入逻辑，Admission 查询不扣额度，不把数据库与 Kubernetes 当作一个分布式事务。
7. 与 W1 约定幂等存储任务：Namespace Ready 后申请 Home，接收稳定 UID/project/PVC 与硬配额结果，Ready 前不允许启动。你不运行任意 root 命令，不自己再分配 POSIX/project 身份。
8. 维护原有登录与账号功能；新用户以安全默认值接入等级和 Home provisioning，不自动给无限配额。后台故障应可恢复、可重试、可审计。

## 验证与交付

测试至少覆盖：匿名/越权拒绝、advanced 不是 admin、三等级矩阵、并发预留、重复审批、授权重放、时钟边界、扩大规格、授权到期/撤销、创建失败释放、账本对账与数据库迁移重启恢复。测试请求与最终业务入口相同，不能只有绕过鉴权的单元调用。

只允许本机隔离验证和集群只读盘点；现场写入待统筹分配范围。不要自行部署服务、修改线上用户/配额或迁移当前数据库。工具缺失或集成点不成立时，向统筹提供证据和可行替代，继续独立可完成部分。

在分支提交代码、OpenAPI、可重现构建与测试，并写 `docs/reports/W2.md`：接口版本、可信链路证据、实测、未执行、风险、迁移回滚与依赖。回复给出分支、commit、报告路径，并优先说明供 W3/W4 对接的契约是否已就绪。
