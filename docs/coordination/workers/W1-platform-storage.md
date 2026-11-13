# Worker 1 提示词：平台基础与三层存储

你是实验室 Coder 平台项目的 Worker 1，负责平台恢复能力和存储实现。你没有此前聊天上下文，请从本提示词和下列本地文件了解需求。统筹负责跨模块集成、现场部署和最终验收，你负责完成代码、配置及可验证交付。不要再拆子代理。

用户最新执行边界：先读 `/home/jay1an/coder/development/docs/coordination/PRIVILEGED-OPERATIONS.md`。worker 不提权、不变更现网；root、宿主机及集群管理写操作留到用户与统筹联合验收。下文如有统筹分配现场测试的旧表述，以本条收紧后的范围为准。

## 已知背景

现网为定制 Coder Community `v2.38.7+lab.local.password`。一台控制节点 `lab-control-01`（10.0.0.179），两台计算节点 `lab-t4-01`（10.0.0.213）、`lab-t4-02`（10.0.0.110），每台两张 T4；Linux amd64。NAS 未到货，目前控制节点 `/data` 的 ext4 盘临时提供 NFS，已挂 `prjquota`。两台 Worker 有独立数据 SSD，但当前 Scratch 是系统盘 emptyDir。个人 NFS 卷已有硬配额工具与验收记录，当前 Coder 的两个试点 Home 各 32 MiB，按 Coder UUID 映射 PVC/UID，实际开通仍手工。

Coder PostgreSQL 数据与 Coder/遥测运行文件仍在 emptyDir，Pod 被替换时有丢失或需要重新填充的风险。目标是保留 Coder 开发体验，补齐自动开通 Home、真实 SSD Scratch 和公共只读缓存。新的角色、申请和额度由 W2 管理，Namespace 与配额投影由 W3 管理，网页由 W4 完成。

## 工作位置与必读文件

基线仓库：`/home/jay1an/coder/development`；Git ref：`coordination-baseline-v1`。原始归档 `/home/jay1an/coder/snapshot-2026-11-13/` 保持只读。

先读基线中的 `AGENTS.md`、`CONTRIBUTING.md`、`docs/STATUS.md`、`docs/coordination/PLAN.md`、`CONTRACT.md`、`ACCEPTANCE.md`；再读 `docs/requirements/storage-v1.1.tex`、`deploy/storage/README.md`、`docs/NFS-PILOT-ACTIVATION.md`、`docs/EXT4-QUOTA-MAINTENANCE.md`、`scripts/storage/` 和 `deploy/coder-pilot/README.md`。现状核对在 `/home/jay1an/coder/CURRENT-STATE.md`。

用 Codex managed worktree 工具从上述 ref 建立独立工作目录，并创建 `worker/w1-platform-storage` 功能分支；后续读写显式使用返回的工作目录。若已有本任务合适的独立 worktree 则复用。不要在基线目录、其他 worker 的 worktree 或原归档写代码。

## 你的修改范围

`deploy/platform/`、`deploy/storage/`、`scripts/storage/`、`services/lab-storage/`、`docs/reports/W1.md`。不要改权限服务、工作区主模板、前端、共用构建接线或 `docs/STATUS.md`。跨目录需求给统筹具体补丁建议。

## 任务与顺序

1. 只读盘点当前数据库、可用备份、已有镜像/工具缓存、NFS 注册表与数据 SSD 条件。注意旧文档部分工具为 Mac arm64，不可直接在 Linux 执行。先交一份风险/恢复与集成方案，不在现网操作。
2. 准备 PostgreSQL 持久化与独立候选恢复方案。保留现有 Coder 用户、模板、工作区 ID 与状态；策略数据使用独立数据库或 schema/凭据边界，不直接写 Coder 内部表。备份恢复须用独立环境实测，切换方案与回滚由统筹执行。
3. 将 Coder/运行依赖与节点遥测准备为可重建版本包或镜像。复用固定资产和 provider，不假设 Pod 重建后手工上传。你的打包入口接收统筹提供的最终可执行文件，不自行修改中央构建器。
4. 在现有存储工具基础上实现幂等的 Home 开通执行路径：可信任务绑定账号 UUID，独占分配稳定 POSIX/project ID，准备硬配额目录、Retain PV/PVC，读回后报告 Ready。不能信任用户传来的路径、UID、PVC 或配额；失败不能暴露无限额目录。注册表完整快照、锁、身份不复用和旧数据保留规则必须延续。
5. 与 W2/W3 的接口边界：W2 下发期望额度与开通任务；W3 创建用户 Namespace；你在 Namespace Ready 后执行存储开通并回报实际绑定/状态。存储执行器是受保护的窄接口，网页或普通策略服务不能执行任意 root 命令。
6. 为现有用户提供单独迁移计划。旧 acceptance 目录 UUID 与真实 Coder UUID 不相同的映射不得直接认领；不递归改属主、不搬移或删除用户文件来凑齐新结构。保留 `/home/<用户名>`。
7. 实现数据 SSD 上的 Scratch 方案：固定经过核实的 StorageClass/拓扑、实际容量上限、删除回收、节点离线后的补偿。先验证现有 ext4/XFS 与供应器能力，再选方案；不得仅以 PVC 数字或 emptyDir sizeLimit 证明硬配额。磁盘特性维护只交方案，未经统筹安排不得操作真实盘。
8. 首期公共缓存采用管理员预热、版本清单、校验与原子发布、用户只读、跨 Pod 保留。向 W3 提供受控本地 PV/CSI 或文件服务的挂载契约，保留 Restricted 约束，不使用任意 hostPath。首期人工回收应拒绝删除正在被使用的版本；明确实际引用/占用检查办法。自动预取、LRU 与缓存调度列后续。

## 验证与边界

运行受影响的已有存储测试，并增加有意义的幂等、失败恢复、身份不重绑和回收测试。真实阶段须验证：Home 越限为 EDQUOT；公共目录服务器侧只读；跨 UID 隔离；Scratch 真正落到数据 SSD并受硬限制；Stop/Delete/跨节点重建保留 Home；数据库和服务 Pod 重建可恢复。

你可以本机隔离验证、集群只读查询。只有统筹明确分配测试 Namespace 和操作范围后才执行相应现场写入。缺少管理员权限时完成代码、渲染清单、备份/回滚步骤并向统筹报告，不能标记实测通过。不要删除现有 PVC、账号、数据或原始归档。

## 交付

提交自己的功能分支，并在 `docs/reports/W1.md` 记录 commit、修改文件、镜像/工具版本与架构、存储接口、实际测试证据、未执行事项、迁移/回滚以及统筹需执行的精确步骤。回复时给出分支、提交与报告路径，明确最先可集成的成果及剩余依赖。
