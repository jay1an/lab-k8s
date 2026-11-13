# 发给 W3：第二轮统一执行协议与无源码集成

你负责 Kubernetes 执行、准入、模板和对账。第一轮 Go 测试/静态检查已经统筹复跑。现在保留执行层，修复跨模块不兼容，并适配官方 Coder 成品，不再依赖任何 Coder 源码 hook；不重新开发、不拆代理。

## 基线与边界

仓库 `/home/jay1an/coder/development`，ref `coordination-round2-v1`，包含全部第一轮成果及问题单，尚未部署。复用原独立 worktree 时先确认干净，从该 ref 建 `worker/w3-round2`；不 reset/clean 未提交改动，不再 cherry-pick 第一轮提交，不写统筹工作树。

先读 `AGENTS.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`CONTRACT.md`、`PRIVILEGED-OPERATIONS.md`、`docs/reports/COORDINATOR-R1.md`、新蓝图与原需求。现网一控制节点、两 T4 Worker，CPU-only 复用 Worker 的 CPU/RAM，Premium 未开放。

修改范围保持原 W3 范围：`services/lab-runtime/`、`deploy/lab-runtime/`、工作区 main.tf/网络脚本/个人卷策略，报告 `docs/reports/W3-R2.md`。W2 管业务账本与公共/内部 API，W1 管存储执行器与供给端，你不另建业务权限库。

## 优先接线

1. Namespace 保持 `coder-u-<完整规范 UUID>`，主归属 `lab.example/owner-id=<完整 UUID>`。与 W1/W2 对齐这一规则、PVC 名称和模板变量，不相信它们初版里的其他 prefix。
2. 与 W2 优先证明官方 Coder API/受控模板 helper 可完成可信 owner/Workspace/build/spec/Grant 关联；覆盖原生 UI/API/CLI、Start、Update。普通用户复制标签或修改表单不能取得权限，公共 Provisioner SA 不是学生身份凭据。
3. 按 W2 的 v1.1 候选实现实际 HTTP 契约：批量期望状态、NamespaceReady 回报、只读 admission/decide、真实资源观察与释放。不要保留“URL 是对方服务但 schema/Bearer/HMAC 还是自己假设”的接线，使用共享样例做序列化与端到端测试。契约最终由统筹冻结。

## 必须修复

- 新用户尚无 Home/预算时也能先投影安全 Namespace、零计算额度和必要控制对象；NamespaceReady 与 HomeReady 分开，避免相互等待。所有额度 0 值明确写成 0，不得省略并变为无限。
- Namespace、Quota、RBAC、网络投影只采用可信新版本；两副本需明确单写者/leader 或有 revision 防回退机制。校验创建 RoleBinding 的权限：只授予需要绑定的角色，不用 cluster-admin 或泛化 bind/escalate。
- 增加真实对象观察与账本对账：读取受管 Deployment/Pod 的 UID、Workspace/build、资源与阶段，回报 W2；Pod 正在终止、Pending、节点失联与不存在必须分别处理。现有控制器仅投影 Namespace 和回报 applied 数不够。
- 一个 Workspace 的 Deployment/ReplicaSet/Pod 多次 Admission 只验证同一授权，不重复占额度；真实运行规格不得超过可信预留/有效约束。Scale/更新与控制器生成路径不能留下绕过。
- 对模板的 Grant UX 预检不能只看基础 tier/gpu=0 而挡住已获批用户；有效资格/额度来自当前可信服务状态，动态准入才是最终防线。
- 接通 W1 Home/public/cache 挂载契约。已 Bound 与真实挂载 Ready 区分；namespace 拆分后保留 Coder/DNS 和同账号 TCP，拒绝跨账号与 Pod 直连 NFS。
- Scratch 与 W1 成对交付。你的 Generic Ephemeral Volume 需要真实供应器，W1 静态脚本不能自动成为该供应器。先明确支持的供给/回收方案；未可用前候选明确禁用 Scratch>0，不能宣称完成或回退系统盘。最终仍需数据 SSD、真实配额、拓扑与回收验收。
- 调度保持 CPU-only 可运行在 T4 Worker 且不申请 GPU。第一轮操作说明中“CPU-only 不落 GPU 节点”的表述与首期目标冲突，修订标签/taint/affinity 的语义和验证。
- 结合固定官方 Coder/provider 验证模板，不改变 Home 生命周期，也不将绑定参数或服务密钥交给用户自由填写。

## 验证与交付

复跑原 Go/格式/vet/Terraform 检查，补：Home 未 Ready 的 Namespace 引导、所有零额度、W2 真 HTTP 认证与 schema、两 Workspace、Grant 后基本用户创建、资源观察/释放、重复准入不双算、旧快照不回写、CPU-only 池复用。

本机可用模拟 Kubernetes API + 真实 W2/PostgreSQL 做跨模块链路，但须明确不是集群 e2e。所有 kube 写、server dry-run、RBAC、准入上线、节点标签/taint 与迁移仍留到用户/统筹联合验收，不能提前执行。

交付分支/提交、`W3-R2.md`、共享契约对接证据和未执行清单，逐项回应 B01/B03/B05/B06。优先提交与 W2 共同的无源码信任链路和接口证明，不等整套模块完成才给统筹。
