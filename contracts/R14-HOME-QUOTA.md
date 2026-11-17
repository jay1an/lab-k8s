# R14：Home 容量生效与真实试点契约

用户已要求实现前端额度到实际硬配额的修改闭环，并实际测试工作区申请/创建、停止释放、数据保留和权限。沿用原 W1–W4，统筹验收和联合部署；worker 不现场写、不 sudo。此轮不再做发布全包/SHA/完整旧认证矩阵。

## 现场基线与范围

- 临时 NAS：lab-control-01 / 10.0.0.179，`/data` ext4/prjquota，独立根 `/data/lab-storage-platform`。NAS 到货后的迁移另做，不引入 NAS Kubernetes 节点。
- 两个真实试点 owner：member `ef9e04e7-5ecd-4248-8d0f-00eaf4a11286`，admin `913005cc-de2e-4ecc-a987-8dd770bcaf98`。两者 Coder 均为普通 member；后者仅为 Lab 管理员。
- 现有 24CPU/64GiB/100GiB 是用户当前配置，**不能写成代码默认或重新 seed**。所有操作读取最新预算，测试修改后按基线恢复。
- 线上 Portal R13F 正常、四张 T4 持续采集。Home executor/runner/Runtime 未实际安装，用户 Namespace 未建，Home 未就绪。保留全部现有目录、库和 PV/PVC。

## 1. 用户操作与容量语义

保留管理员“保存额度”和“配置 Home”入口，不另建平行门户。

- `limits.home_bytes`（me 中为 `usage.limits.home_bytes`）是管理员设定的**目标上限**。
- `home.quota.hard_limit_bytes` 是最近一次**实际回读确认的上限**，不应在任务创建时先改成目标值。首次未落实时为 null，不能标为已配置。
- Home 初建只按当前预算建；未申请 Home 时修改预算不自动创建目录。
- 已有 Home 保存新容量，要形成真实 resize 任务，不再悄悄只更新 budgets。异步返回处理中，完成后目标与实际值一致才显示完成。
- 本轮采用**停止工作区后调整**：有运行/预留资源或仍使用 PVC 的 Pod 时拒绝调整，给出“先停止相关工作区”。不自动杀任务。
- 扩容和缩容都要实现。缩容小于实际已用量时拒绝，不删文件；已配置 Home 的 null/0 不得解释成解除硬限制。
- 同目标重复提交复用任务；已有调整任务时不同目标拒绝。初建 PENDING 修改目标可原子同步，LEASED 时不能改正在执行的目标。
- 失败保留数据、实际身份和最后验证值，可重试；旧 FAILED 任务不能只把 Home 改成 PROVISIONING 却永远不可领取。可创建新任务代次重试，旧 receipt 保留、旧结果不能覆盖新任务。

## 2. 内部任务兼容扩展

保留现有 claim/report 地址、worker/lease/attempt fencing 和已有初建任务。

- claim 的 `operation` 可选：`provision` / `resize`，缺省视为 provision；只有 resize 新流程使用它。
- resize 任务带 `previous_quota_bytes`（已确认的旧上限）与现有 `quota_bytes`（目标），均为正整数 MiB 对齐。初建无 previous。
- W1 本地 Unix API 可增加同义的 operation/previous 字段；用户、目录、Namespace、UID/project/PV 仍必须由可信 UUID 绑定确定，不接受调用者任意指定路径或对象。
- report 可增加 `used_bytes`，只接受实际测量非负值；现有 hard_limit_bytes 必须精确匹配任务目标，身份/claim/volume/Retain/NFS 和租约验证继续。
- W2 负责 Go DTO/migrations/内部契约说明；W1 负责自己目录下 Python/parser/schema。对外 Portal 接口优先复用已有 status、目标额度、实际 quota、task_id、last_error，不为此更换整套接口。

## 3. 执行与存储绑定

保持用户 UUID、UID/GID、project ID、数据目录、逻辑 Home claim 名不变；新配额生效前后都不能产生无上限窗口。

当前静态 CSI NFS PV/PVC 使用空 StorageClass。**不能假设直接 PATCH PVC 就能扩缩容**。采用受控维护/重新绑定方案时：

1. Policy 先把 Home 标为处理中，阻止新工作区启动；与准入使用同账号锁，避免同时开始 resize/start。
2. W1 再独立检查真实集群无 Pod 使用该 PVC、对象归属和已用量，防止排队期间状态变化。
3. 回读当前硬限额和项目身份；执行非零目标并回读。只处理该账号的专属 Retain 绑定，必要时维护重建存储 API 对象，不能删除 Home 文件、不能移除其他用户对象或随意去 finalizer。
4. 目录/导出/配额/绑定验证完后报告 READY。中途失败记录阶段，能幂等恢复；实际文件不移走、不新分配 UID/project。

存储执行 RBAC 需要 Pod 只读及有限维护权限时，只给试点对象/Namespace 的最小授权并交统筹审阅，不给通配管理员权限。真正宿主配额/挂载由联合窗口验证，FakeKube 不能算实际挂载通过。

## 4. Runtime 与领取前置

现有 W2 `ClaimStorageTask` JOIN `namespace_status` 且只领 ready=true；所以仅安装 root 服务或手工创建 Namespace **不会完成闭环**。必须由真实 Runtime 创建/验证并回报 NamespaceReady，不手改 DB 假造 ready。

- W2 desired-state quota 增加 `home_storage_bytes`：初建为当前目标容量；调整期间至少容纳 `max(目标, 旧实际绑定)`，完成后收敛为新实际/目标，不能留下固定100Gi限制。
- W3 消费该字段，为唯一 `lab-runtime-budget` 管理 Home 的 PVC 数量（当前 Home-only=1）及 requests.storage。缺预算/不允许 Home 时保持明确零，不出现全群无限存储。
- NamespaceReady 不等于 HomeReady；Home 未就绪/调整中不能因此不能领取初建任务，计算创建仍受 Home gate 保护。
- controller 与 admission 实际执行范围均限两试点 owner；不能只缩 webhook selector、controller 却管理整个 Policy 用户表。基础服务和旧命名空间不受本轮准入影响。

## 5. 工作区试点验收

先 CPU 2核/4GiB/0GPU、Scratch/公共卷关闭，复用两节点已缓存镜像及本地 provider；后续再批准单卡 GPU。

| 操作 | 必须观察到的结果 |
| --- | --- |
| 前端设 Home 容量并配置 | 真实配额/已验证 NFS/Bound Retain卷与页面一致，无固定100Gi假值 |
| 空闲 Home 扩容、合法缩容 | 同一文件/身份保留，实际硬限额同步，任务完成才显示生效 |
| 低于已用量/有挂载时调整 | 明确拒绝，无文件删除、无假成功 |
| 成员创建 CPU 工作区 | Coder build成功、Pod Running、Policy占用与集群实际对应 |
| 停止/删除 | 观察到真实工作负载消失后释放计算账本；Home和文件保留 |
| 重建/换计算节点 | 同一 Home 可读写，旧文件存在 |
| 错 owner/未批准版本/无Home/超额度/未批准GPU | gate/准入拒绝，无不应产生的Pod或占用 |
| 普通成员改额度/审批他人 | 后端拒绝；Lab管理员权限不等于Coder owner |

联调准备先出可执行、可审阅的两阶段包：A Runtime/Namespace+Home，B 模板/准入+CPU测试；统筹提供真实 Secret/证书/镜像版本并与用户联合执行。不要等所有网页功能做完才准备 Home，也不要跳过 claim 的真实 NamespaceReady 前置。
