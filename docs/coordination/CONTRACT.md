# 共同接口与行为约定

**R16增量需求（2026-11-19）**：SSD共享个人空间按用户UUID/统一POSIX身份绑定，逐用户不同硬上限、本人多workspace跨节点共享、跨用户挂载/文件/API隔离；stop/delete workspace保留空间。本人可选自动同步NAS/立即同步，成功提交备份后才更新上次成功时间，失败保旧时间。W2先交独立SSD增量契约/真实样例供W1/W3/W4，旧冻结公开契约不破坏。Scratch本轮暂时关闭：正数业务申请/参数拒绝，兼容字段保0；不删除历史记录，Pod必要/tmp与ephemeral-storage保持。详见 [R16方案](SSD-PERSONAL-VOLUMES-PROPOSAL.md)。当前授权为代码/本机合成测试，现网身份、预算、Home、数据与旧运行workspace不修改。

当前以 `ADR-002-OFFICIAL-CODER.md` 为最新路线：官方 Coder 成品、公开 API、可信模板和独立 Lab 服务。开发协议为 `contracts/FREEZE-v1.1.md` 与第三轮复验后的 `contracts/R4-EVIDENCE.md`；网页只使用未改版的 `contracts/portal-public.v1.1.openapi.yaml`，内部采用独立监听、角色 Bearer、批量 desired-state 与 claim/report。第四轮本机集成已通过，当前以 `docs/reports/COORDINATOR-R4.md` 的结果和现场限制为准，不能据此直接部署。下文基础行为仍适用，旧签名/源码 bridge 路线不再执行。

当前实现验收已更新至 `COORDINATOR-R4.md`：本机主流程通过、现场未验证。首期新 build 需等前一实例确认释放；不能以“变更规格”名义提前退账。相同 build 重试幂等；失效 intent 不重新放行。网页重复申请按原公开契约返回 409＋原申请，公开版本不变。

用户已补充执行边界：所有 root、宿主机管理及集群管理写操作留到用户与统筹联合验收。worker 只做代码、清单、非提权测试和允许的只读查询；详见 `PRIVILEGED-OPERATIONS.md`。该约定收紧旧提示词中现场测试的授权范围。

## 身份、权限和数据所有权

- 唯一用户主键是不可变 `coder_user_id`，规范 UUID。用户名只显示，不作为授权或存储所有权主键。
- 用户只能访问自己的额度、请求、授权和存储状态；审批、改等级、改额度、停用由独立 `Platform Admin` 权限控制。不能把 `advanced` 当管理员。
- `tier` 取 `basic|gpu|advanced`。请求池取 `cpu|gpu-standard|gpu-premium`。`system` 只属平台。
- 浏览器只使用已验证 Coder 会话；后端从会话取主体，不能信任请求体或普通请求头里的用户 ID、角色、Namespace、UID、PVC 或批准标志。
- 后端内部调用必须验证服务身份。管理员引导不能靠“第一个请求者自动变管理员”；必须绑定已有可信管理员或受保护配置。
- 用户 Namespace 与 Workspace/Grant 的关联必须由服务器记录和验证。最终工作负载与真实 Coder Workspace owner 一致，不能只验证请求来自公共 Provisioner ServiceAccount。
- Home 的 UID/GID、project ID 与目录由存储侧永久登记，W2 保存其可信结果；两方不得各分配一套身份。旧合成试点卷与真实账号的映射需审阅，不能按路径直接认领。
- 停用或删除 Workspace 不删除 Home/PVC/配额注册表。账号回收与数据删除是独立的受控流程。

## 单位和资源核算

- API 数量使用明确字段：CPU 为整数 millicores，内存与存储为整数 bytes，GPU 为整卡非负整数，租期为整数 seconds；时间使用 RFC3339 UTC。网页显示可转换为 vCPU/GiB/用户时区。
- Quota 至少区分 CPU、RAM、标准 GPU、高性能 GPU、工作区并发数、Home 和 Scratch。高级计算等级不隐含无限存储。
- 配额账本是“同一用户的已占用资源 + 互斥的未兑现预留”的合计，明确状态转换，不能既计入 running 又重复计入同一 reservation。
- Pending、Init container/sidecar、Pod 更新与滚动替换的有效资源要明确核算。资源池上限不能由 `nvidia.com/gpu` 总数一个字段替代。
- 批准 Grant 不等于物理资源预留；界面分别显示额度不足、审批不足与调度等待。
- 接受创建的前置条件包括账号 active、Home Ready、资格或有效 Grant、用户额度、允许的规格和安全配置。额度决定准入，实时利用率仅用于展示与调度参考。

## 状态与操作

- Request 至少支持 `PENDING|APPROVED|REJECTED|CANCELLED`，具体状态转移和资源租期由 W2 写入 OpenAPI，不将 Request 与 Grant 状态混为一谈。
- Grant 至少支持未到生效时间、有效、到期、撤销的判定；包含用户、资源池、最大规格、有效期、关联请求/工作区和可用次数或并发范围。
- Reservation 至少区分预留、兑现为工作负载占用、释放、超时。外部失败可幂等补偿；Admission 不负责扣款或写账。
- 创建、审批、预留与重试提供幂等键；并发使用数据库事务/约束防止超用。Start/Update 必须重新验证有效规格和资格。
- 停止/删除应释放计算占用并保留数据；控制器须按真实对象对账，不能仅凭前端点了 Stop 就立即承诺 GPU 已释放。
- 租期到期对新建/重启的限制必须覆盖已超出基础资格或额度的请求，即使基础 tier 本来允许该池，也不能继续使用已到期的额外额度。
- 自动强停默认关闭；记录到期与待回收状态。以后启用强停时走 Coder 生命周期，提前通知并提供 Checkpoint 机会，不用删除 Home 实现回收。
- Home 开通状态、有效限额和实际已用量分别表达。真实用量尚无法取得时返回 unknown/不可用，不能填 0 冒充空盘。

## 对外接口草案

建议保留公共前缀 `/api/v2/lab/platform`，由独立网关路由到 Lab API；不向官方 coderd 注入 router。内部服务路由独立、不得经浏览器代理或共享签名升级权限。W2 负责验证官方 Coder 会话接入、服务范围和最终路由。

至少提供：当前用户的等级/额度/占用/授权，资源池能力，自己的申请列表与详情，提交/撤回申请，管理员批准/拒绝/撤销、用户等级与额度管理，Home 开通/重试与状态，管理员审计。

创建 Workspace 通过公开 API Broker 或受控模板 helper 实现，由 W2/W3 用固定官方版本证明；不再引入 Coder 服务端源码 hook。决定必须写清原生 API、CLI、Start/Update 的覆盖、真实 owner/build/spec 绑定与失败补偿，不能只保护新网页。

OpenAPI 必须给出分页、排序、鉴权、对象所有权、幂等、状态转换、错误响应和单位。统一业务错误至少包括 `ACCESS_DENIED`、`APPROVAL_REQUIRED`、`QUOTA_EXCEEDED`、`HOME_NOT_READY`、`GRANT_EXPIRED`、`STORAGE_UNAVAILABLE`、`NO_CAPACITY`。不把普通 Pending 误报为权限失败。

内部契约至少包括：可信 Workspace 身份/规格快照、只读准入判定、Namespace/Quota 期望状态、实际资源回报、预留确认/释放、Home 开通的幂等任务与受保护执行结果。内部服务不接受任意主机路径、命令或下载 URL。

## 模块之间的单一负责方

- W2 是业务权限、Grant、Reservation、配额账本和审计记录的唯一写入逻辑负责人。
- W3 将期望状态投影到 Namespace/RBAC/ResourceQuota/网络策略，并根据真实资源向 W2 对账；不能另建一份业务权限数据库。准入查询无副作用，受管创建失败时拒绝放行。
- W3 创建 Namespace 并报告 Ready 后，W1 在批准的 Namespace 内开通 PV/PVC 和后端目录/限额，报告可信绑定与 Ready；W2 记录状态后允许创建。
- W1 是 POSIX/project 身份注册表、后端配额和存储开通执行的唯一负责人。故障时不开放不限额目录，不用放宽权限解决失败。
- W4 仅消费最终 API，不复制策略判定，不从按钮、浏览器缓存或 UI Label 推导真实权限。
- W2 交付独立 Coder API/认证适配与受控模板 helper；W4 交付 `web/lab-portal/` 独立网页。旧源码 overlay 只作历史评审/恢复资料，不接入新构建。官方 Coder 产物/Helm 候选由 W1 准备、统筹统一集成。

## 存储与网络

- 保持 `/home/<用户名>`、`/datasets`、`/models` 的现有兼容；若增加 `/mnt/*` 等入口使用明确兼容方案。Home 生命周期独立于 Workspace。
- Cache 只放清单允许的公共版本；管理员预热、校验后原子发布、用户只读、工作区删除后可复用。使用中缓存不可淘汰。首期支持静态清单与人工回收，不虚构自动命中或下载功能。
- 普通工作区保持 Restricted 安全约束；节点缓存优先使用受控本地 PV/CSI/文件服务，不给用户任意 hostPath 或宿主 Socket，不降低整个 Namespace 的安全等级来省事。
- Scratch 使用节点数据 SSD，拓扑绑定、容量硬限制、删除回收与孤儿卷补偿均需验证；禁止未经盘点对真实磁盘执行格式化、在线特性切换或递归改权。
- Namespace 变化后重做网络选择器：保留必要的 Coder/DNS 连通与同账号跨节点 TCP 通信，阻断跨账号访问和普通 Pod 直接访问 NFS RPC。不能为了让卷工作而扩大 Pod 的网络范围。

## 构建、数据与报告

- 原始快照只读复用。Linux 发布产物必须是 amd64；先查已有工具、源码与镜像缓存，不能把 Mac arm64 工具拿到 Linux 执行。
- 不提交密码、Token、私钥、kubeconfig、数据库备份、镜像或用户数据。报告使用合成账号与摘要，不输出凭据。
- 自己的 worktree/分支内提交。中央构建与部署统一由统筹接线；不能各自上线另一套不兼容入口。
- W1/W2/W3/W4 的报告写入自己的文件；记录实测与未执行，不以 mock 测试代替真实授权、配额或落盘验收。
