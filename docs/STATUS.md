# 当前状态

更新2026-12-03；中央 `/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。
旧状态全文：[历史归档](coordination/history/STATUS-before-r34j.md)。历史“本地密码/emptyDir/Scratch”不是现网。

## 本轮核实

- 两计算节点均Ready，镜像清单均有 `lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed`，用户无需重复导入。证据target/prepare-gpu-r33l/checks/node-import-observed.json。缓存就绪不代表GPU工作区/CUDA已验。
- 控制.205当前enp1s0/10Gbps/MAC7c:b6:11:15:af:06，Intel82599ES/ixgbe，旧enp2s0 down。PCIe Gen2 x4可容纳单10G带宽；计算节点25Gbps为用户先前观察，本次免密SSH不可用，未重新读其NIC。
- 用户288.6MB/s是10GB归档的SCP传输，约2.31Gbps；未取得传输当时CPU/磁盘/重传指标，尚不能确定SSH、磁盘还是链路限制。
- 当前负载低，可用内存约10GiB，磁盘不忙，API一次读取0.038s；到两计算节点/NAS各3次ping，均值0.18–0.26ms、无丢包。短测不能代表满带宽。
- Codex近一小时10次模型列表刷新超时，并有后台attestation/analytics告警，不能据此认定生成请求失败。本次模型输入约8万token；旧AGENTS/STATUS分别168413/74178字节，已原样归档并缩短入口。未改全局模型/推理/代理设置；以后减少历史读取/重复QA/大输出，保持目标测试。

## R34：管理员盘迁移与NAS备份已通过

[本轮现场记录](reports/COORDINATOR-R34L-LIVE.md) · [完成证据](coordination/evidence/R34/admin-longhorn-ready-20261202.json)。
Policy/schema27已发布acb5ce5f…，私密数据库备份已留存。r8-admin已正常登记10000/10000/r8-admin，门控空盘检查→canonical切换→真实Runtime init/READY通过；管理员登录/权限保持，现可正常启动工作区。
容量100GiB，Longhorn单副本RWX；初始化在lab-t4-02，实际副本在lab-t4-01/data/longhorn。整卷快照备份NAS Completed/100%，门户上次成功对应2026-12-02 20:45:35 SGT。
24个claim中仅管理员的claim实例/后端变化，其余23个UID/spec不变。旧NFS PV/源目录暂留待退役，未删除用户文件。

现场发现Longhorn会自动缩短超过40字符后端名，已修正CSI映射并回填部署输入/检查：PV/Policy名是lab-home-913005ccde2e4ecca9878dd770bcaf98-r34；实际Longhorn handle为lab-home-913005ccde2e4ecca9878d-ea93c76f。
备份/位置均按真实PV→handle解析，已通过；不伪造READY。实际名字dry-run正反例过，未重跑历史矩阵。

剩余收尾为 r8-member 额度释放、旧账号/个人盘和兼容地址。用户已批准这一范围。
持续观察器已重载管理员映射，位置采集已核对。
本轮重大进展源码已实际推GitHub工作分支integration/review-round6-closeout，远端50ee0dd0d94d6be280f6fc69f04282159c57a871已核；main仍b5d76d1。此推送结果仅本地续记，不重复push。

**R34S Runtime 已发布并就绪。** [W3 报告](reports/W3-R34S.md)。合流 `44b2080`，Runtime 全模块测试通过。控制节点已导入 `9ba7c581…`，13:50:42（新加坡）完成单容器滚动更新。部署验收核对了 24 个 PVC，工作区无需重启。回执见 `target/prepare-runtime-r34s/checks/published.json`。
14:06（新加坡）Kubernetes 自动回收 r8-member 的 Deployment、ReplicaSet。官方 Coder 停止重试作业成功，状态 `stopped`。该成员在 Coder 与 Policy 仍暂停，IdP 身份已核验。一条预留仍为 `COMMITTED`，现场无工作负载。Policy 同一预留的两条 Pod 观测中，最近一条已记为缺失，11 月 24 日的 Pod 仍记为运行。需修正多 Pod 在完整扫描后的缺失观测，再核对释放。
控制节点的旧备份已独立归档至 `192.168.1.201:/nas/platform-backup/legacy-control-r34`，63 个条目读回，源保留。`default` 已迁到该目录，实测从 NAS 恢复独立 2 GiB RWX 卷并读回四个测试文件。临时恢复卷已清理，`nas-main` 的地址、配置和用户卷核对无变化。两观察器 active，管理员个人盘 READY，副本位置观测为 lab-t4-01。
七组旧 NFS 试验 PV/PVC 和两个旧 Longhorn 试验卷已清理，旧管理员已解绑的 NFS PV 已删除。旧 NFS 目录保留。`10.0.0.179` 余 r8-member 旧 Home 绑定待处理，兼容地址服务继续运行。现场证据见 `target/prepare-retirement-r34s/evidence/`。

**R34T 候选暂缓发布。** W3 `b6fbdb5` 能追踪上线后见过的多个 Pod，[W5](reports/W5-R34T.md) 复测通过了两个 UID 已在 Runtime 中的情况。现场升级前的 `lab-runtime-state` 只存最近一个 Pod UID，Policy 仍存两个；直接换镜像无法补齐被旧缓存遗漏的 UID。协调复测还发现，Pod 列表为空、Deployment 仍存在时，已知 UID 的分支会发起释放。两项独立隔离探针均复现，结果在 `target/review-r34t-coordinator/results.txt`。现场仍无旧工作负载，目标预留仍为 `COMMITTED`。
W2 `51864a7` 已交付只读接口，W3 `fdd2de7` 已接线。W5 隔离 PostgreSQL 和 Policy HTTP 测试确认仅持久化 B、首次扫描已无 A/B 时可恢复身份并释放预留，重复扫描账本保持为零。统筹复跑 W2 的精确查询测试通过。
**新发布阻塞是独立的定时回收路径。** W3 候选在 Deployment 还在、Pod 列表为空时，发出两条完整 `missing`，显式释放请求为零。Policy 真 PG 探针对同样两条记录执行现网使用的 `ExpireReservations`，账本从 `COMMITTED` 变成 `RELEASED`，回收计数 1。W5 短时检查覆盖显式释放，需在负例主动执行真实定时回收逻辑后复查账本。证据见 `target/review-r34t-coordinator/sweep-{runtime,policy}-results.txt`。待修复两条释放路径的共同门控后再验收发布。

## GPU与镜像分发

离线冻结157984982c80f0e5b4789fc78c7eb52926bf1709；两UID NSS/Home、Torch/CUDA Python导入、Jupyter/浏览器VSCode HTTP、只读根、准确镜像引用已验。10.79GB归档复用，无新下载；两节点缓存现已核实。
真实单T4 Grant/GPU模板/工作区/CUDA运算及额度释放尚未执行，现有CPU模板/用户实例不自动变更。

后续建议私有OCI registry：构建push，仓库文件落NAS，节点按缺失层拉取并缓存。本轮未部署registry，不假设NAS设备可直接运行服务；registry若放控制节点，数据分发仍受控制节点10G链路约束。NAS不会替代运行时本地层。

## 现网基线

- 官方Coder2.38.7/OIDC，独立持久PG、Policy/Runtime/Resources/中文Portal。门户https://coder-candidate.lab.internal/lab/、身份域名idp-candidate.lab.internal均指.205。
- 部署Policyacb5ce5f…（R34K）、Runtimed1c59d23…、Portala50d213b…；schema27已部署，管理员盘已实际迁移/备份通过。
- CPU模板68050cc3-94a0-4f31-95ba-8cefacb957fd，发布版本9d821070-0147-4519-b58e-527049e8a7cd；用户实例是否更新需逐个观察，不自动重启。
- r8-admin UID10000/Home100GiB；r22a UID31011/Home1GiB；r22b UID31012/Home100GiB。Longhorn1.13 V1单副本RWX、Retain、可扩容，数据在计算/data/longhorn；Stop/Delete均保留个人盘。NAS公共/datasets、/models只读；无新Scratch。
- 三节点Ready，两计算节点各2T4；NAS.201外部NFSv4.1:/nas、配置30000000MB/实测约28.61TiB，不加入K8s。nas-main在真实NAS，default旧目标仍是控制/data/lab-longhorn-backup。network-current.json部分NAS初次接入字段为历史观察，目标以实际查询为准。
- 公网入口、Tailscale自动接入、GPU真实试点及私有registry尚未验收/部署。用户现有工作区和数据保持。

## 协作

统筹指导/审查/QA/已授权现场集成；worker不root不写现网。只测新增/受影响功能，不例行全SHA。缓存/大陆可信源优先、总下载限速5MB/s。小轮本地提交，大进展验收后推工作分支，main不自动更新。
