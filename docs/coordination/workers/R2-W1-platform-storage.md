# 发给 W1：第二轮平台与存储修订

你负责实验室平台的存储和恢复。第一轮成果已被统筹读取并复验；本轮在保留可用代码的基础上修订，不重新开始，不再拆代理。

## 背景与基线

现网是定制 Coder v2.38.7、一台控制节点、两台各两张 T4 的 Worker，控制节点暂供 NFS，NAS 未到货。用户新增蓝图后，决定用官方 Coder 成品，通过 Helm、API 和模板集成独立 Lab API/Runtime/Portal，不再把业务补丁打入 Coder 源码。现网继续保留，先准备独立候选验证。

仓库 `/home/jay1an/coder/development`，第二轮 ref `coordination-round2-v1`。所有第一轮代码与报告已在其中，未通过发布验收。可以复用你原独立 worktree，确认干净后从新 ref 创建 `worker/w1-round2` 分支；如有未提交改动先保留并报告，不 reset/clean。不要再次合入第一轮提交，不写统筹工作树或原归档。

必读：`AGENTS.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`CONTRACT.md`、`PRIVILEGED-OPERATIONS.md`、`docs/reports/COORDINATOR-R1.md`、`docs/requirements/implementation-blueprint-v1.md` 和两份原始 tex。文档示例不是现场执行授权。

修改范围：原 W1 范围，加 `helm-values/coder/`、`clusters/pilot/coder/`；报告写 `docs/reports/W1-R2.md`。不改 W2 业务 API、W3 主模板、中央构建或网页。

## 必须修订

1. 准备固定官方 Coder 产物和官方 Helm 的候选配置。核对 Chart/app/image 实际版本和 Linux amd64 digest，优先复用归档资产。不要升级 K8s/数据库/provider，也不要重新编译完整 Coder 或带入旧 policy-bridge。
2. 数据库迁移仍为独立候选恢复：先备齐可重建官方运行包与原定制版恢复包，再考虑停写/切换。修正报告中先缩容 Coder、后依赖其 emptyDir 运行文件恢复的顺序。不执行任何现场切换。
3. 新用户 Namespace 统一 `coder-u-<完整规范 UUID>`，主归属标签 `lab.example/owner-id=<完整 UUID>`，PVC `home-<uuid32>`。修正 `_binding`、旧 renderer 的 metadata.namespace/claimRef 与 Namespace 查询，不能只改一个 prefix。legacy 绑定单独保留，不按新名称重建旧数据。
4. 修复真实 PV/PVC 的幂等：claimRef 只比较可信身份字段并验证必要 UID，正常服务端附加字段不导致冲突；容量按 Quantity 语义比较，`1Gi` 与 `1024Mi` 等价；同样验证 CSI server/share、读写模式与绑定。添加真实 API 形状的回归，覆盖已 Bound 重试。
5. 修复 display username 兼容，不能因不参与存储身份分配的用户名大小写而拒绝既有有效 Coder 账号。
6. 和 W2 对齐真正的开通任务流。首选受保护存储 runner 从内部窄接口领取任务、执行原执行器并回报结果，W2 Pod 不挂 root Socket、不拿 root 密码。可以保留本机 Unix Socket 内核，但必须提供可部署的 runner、systemd 与最小 RBAC/凭据交付方式。服务运行时的提权边界由管理员验收安装，本轮 worker 不执行 root。
7. 为动态 NFS home 导出交付受控流程：只管理专属片段，验证客户端允许列表、有效导出、服务端配额与实际挂载。目录准备/PVC Bound 不能冒充 NFS 已挂载 Ready。与 W2/W3 分开 NamespaceReady、HomeReady，失败安全重试。
8. Scratch 供给需与 W3 成对设计：你现有静态分配器不是 Generic Ephemeral 的动态供应器。提供明确已支持配额的本地供给/回收方案和接口，禁止声称已有 `scratch-local` 可用；未具备前由候选显式禁用 Scratch>0。保留数据 SSD/真实硬限制/回收的最终要求。
9. Cache 保留管理员预热、校验、只读与不误删使用中版本的实现，与 W3 的受控挂载契约对齐，不降低 Restricted。
10. 修订管理员操作清单：消除 Secret 连接串 `<same>` 等不可执行占位，不把 Secret 等同加密；回滚不得对含 PV/PVC 的整份清单执行 delete；设备/配额未知必须如实记录，特别是 lab-t4-02 尚未核实。保护已存在注册表、Home、PV/PVC 和备份。

## 验证与交付

先交给 W2/W3 可对齐的存储任务/结果 schema 与实际供给能力说明，最终共同契约由统筹冻结。无需互相 cherry-pick 全部代码，可读取统筹同一基线中的其他模块。

复跑已有 19+45 测试并补上述回归。做用户态真实 HTTP/Unix Socket 队列链路测试，Kubernetes/配额的模拟明确标注；所有真实 root/NFS/磁盘/集群写测试标“待联合验收”。

交付分支、提交、`W1-R2.md`，逐项回应 COORDINATOR-R1 的 B01/B03/B04/B06/B07；说明实际测试、未执行、外部依赖、候选部署与回滚。不要自行部署或申请 root。
