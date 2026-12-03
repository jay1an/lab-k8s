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

旧 NAS 存储兼容已退役；原目录及旧备份源保留。
持续观察器已重载管理员映射，位置采集已核对。
本轮发布与退役记录归入 GitHub 工作分支 `integration/review-round6-closeout`，管理员盘迁移的上一检查点为 `50ee0dd`。

**R34S Runtime 已发布并就绪。** [W3 报告](reports/W3-R34S.md)。合流 `44b2080`，Runtime 全模块测试通过。控制节点已导入 `9ba7c581…`，13:50:42（新加坡）完成单容器滚动更新。部署验收核对了 24 个 PVC，工作区无需重启。回执见 `target/prepare-runtime-r34s/checks/published.json`。
14:06（新加坡）Kubernetes 自动回收 r8-member 的 Deployment、ReplicaSet。官方 Coder 停止重试作业成功，状态 `stopped`。该成员在 Coder 与 Policy 仍暂停，IdP 身份已核验。一条预留仍为 `COMMITTED`，现场无工作负载。Policy 同一预留的两条 Pod 观测中，最近一条已记为缺失，11 月 24 日的 Pod 仍记为运行。需修正多 Pod 在完整扫描后的缺失观测，再核对释放。
控制节点的旧备份已独立归档至 `192.168.1.201:/nas/platform-backup/legacy-control-r34`，63 个条目读回，源保留。`default` 已迁到该目录，实测从 NAS 恢复独立 2 GiB RWX 卷并读回四个测试文件。临时恢复卷已清理，`nas-main` 的地址、配置和用户卷核对无变化。两观察器 active，管理员个人盘 READY，副本位置观测为 lab-t4-01。
七组旧 NFS 试验 PV/PVC 和两个旧 Longhorn 试验卷已清理，旧管理员已解绑的 NFS PV 已删除。旧 NFS 目录保留。现场证据见 `target/prepare-retirement-r34s/evidence/`。

**R34T 已合入并通过发布预检。** 评审版本 `ee420f8` 含 W2 `51864a7`、W3 `1c60b02`。[W5 报告](reports/W5-R34T.md) 用真实 Policy HTTP 和隔离 PostgreSQL 验证，部署仍存在时运行定时回收，预留及额度保持；移除后两条 Pod 记录收敛，额度只在首次释放时回落。统筹复跑了原定时回收缺口、Runtime 全模块测试以及 Policy 的精确读取/回收测试。
离线包 `target/prepare-control-r34t` 已导入两张镜像并发布。Policy `b7aa088f…` 就绪后，内部接口认证成功、匿名访问拒绝，正好读到一条仍活跃的旧 Pod 记录。首次探测早于 Service 转发就绪，补了有限重试后通过，再滚动更新 Runtime `d277d384…`。发布验收保持 15 个现有 PVC 的 UID/spec，工作区无需重启。
**旧成员退役已完成集群侧验证。** Policy 实测同一预留下两条 `missing`，预留 `RELEASED`，活动预留为 0，释放审计为 1。官方 Coder 删除作业成功，工作区查询返回 410；IdP 精确匹配账号已删除。Coder 按 UUID 仍能查询历史身份，已通过只读检查核对 `deleted=true`，管理员及两名现行成员仍存在。旧 NFS PVC/PV 已清理，源目录保留。管理员真实 OIDC 登录正常，Longhorn 个人盘 `READY`。
**宿主机退役完成。** 用户确认执行了先计算节点、后控制节点的顺序命令；控制节点核实 `10.0.0.179` 已撤下、服务已禁用、四个旧导出文件已备份并移除。统筹 SSH 到两台计算节点需要交互认证，计算节点路由以用户终端执行结果为准。现网无旧地址 PV 依赖。退役后复测门户 HTTP 200、管理员 OIDC 登录成功、个人盘 READY 且位置采样新鲜。`default` 和 `nas-main` 均可用。证据见 `target/prepare-retirement-r34s/evidence/r34t-host-retire-verified.json`。停用对象的历史配置继续保留，恢复这些对象须采用当前 LAN/NAS 配置。

## GPU与镜像分发

离线冻结157984982c80f0e5b4789fc78c7eb52926bf1709；两UID NSS/Home、Torch/CUDA Python导入、Jupyter/浏览器VSCode HTTP、只读根、准确镜像引用已验。10.79GB归档复用，无新下载；两节点缓存现已核实。
真实单T4 Grant/GPU模板/工作区/CUDA运算及额度释放尚未执行，现有CPU模板/用户实例不自动变更。

**R35 单卡现场预检。** `r22a` 的 Longhorn Home 与 NAS 公共只读声明均已绑定。两计算节点均 Ready，各有 2 张 T4 且已缓存试点镜像。调用真实 Policy `POST /internal/v1/gpu-types/refresh` 得到 T4 容量已知、总数/可用数 4/4，但 `node_selectors_verified=false`。GPU 准入要求该证据，现有刷新只更新容量；现网资源池也只有 CPU。已生成并通过试点配置校验 `target/prepare-gpu-pilot-r35/pilot.tfvars`。Coder 的模板 RBAC 未启用，试点模板须使用可信所有者身份限制 `r22a`。预检未发布模板、发放 GPU 授权或创建工作区。下一轮先补可信 selector 校验及受限模板注册，再做真实 CUDA。
W3 `b03ed39` 的模板预览、允许 `r22a`、拒绝其他 owner 三项 Terraform 测试已复跑通过，导入包为 `target/prepare-gpu-pilot-r35/workspace-r35.tar`。W2 `a5d7fb2` 暂缓合流：隔离 PG 用例里一台合格 T4 节点和一台混卡节点带相同 selector 标签，Policy 仍标记 `verified=true`，最终 selector 会覆盖两台。另一个实际 HTTP 用例里 Resources 缺一张卡的 `uuid` 属性时，集群资源页返回 503。复现分别见同目录 `evidence/selector-coverage-results.txt`、`evidence/snapshot-compat-results.txt`。W2 修订后交 W5 联合验收，再准备现场发布。
[W5 联调报告](reports/W5-R35.md) 已交付，基线仍为 W2 `a5d7fb2`、W3 `b03ed39`。通过双节点纯 T4 与 owner 门控正对照，再现两项 W2 阻塞。下轮只发 W2，待新提交后由 W5 复测调度范围和资源页兼容；现有 W3 模板包可复用。

后续建议私有OCI registry：构建push，仓库文件落NAS，节点按缺失层拉取并缓存。本轮未部署registry，不假设NAS设备可直接运行服务；registry若放控制节点，数据分发仍受控制节点10G链路约束。NAS不会替代运行时本地层。

## 现网基线

- 官方Coder2.38.7/OIDC，独立持久PG、Policy/Runtime/Resources/中文Portal。门户https://coder-candidate.lab.internal/lab/、身份域名idp-candidate.lab.internal均指.205。
- Policy `b7aa088f…`、Runtime `d277d384…`（R34T）、Portal `a50d213b…`；schema 27，管理员盘已实际迁移并完成整卷备份。
- CPU模板68050cc3-94a0-4f31-95ba-8cefacb957fd，发布版本9d821070-0147-4519-b58e-527049e8a7cd；用户实例是否更新需逐个观察，不自动重启。
- r8-admin UID10000/Home100GiB；r22a UID31011/Home1GiB；r22b UID31012/Home100GiB。Longhorn1.13 V1单副本RWX、Retain、可扩容，数据在计算/data/longhorn；Stop/Delete均保留个人盘。NAS公共/datasets、/models只读；无新Scratch。
- 三节点 Ready，两计算节点各 2 张 T4；外部 NAS `.201`，NFSv4.1 `/nas`，实测约 28.61 TiB。`nas-main` 用于个人盘备份，`default` 指向真 NAS 上的旧备份归档目录，现行地址见 `deploy/platform/network-current.json`。
- 公网入口、Tailscale自动接入、GPU真实试点及私有registry尚未验收/部署。用户现有工作区和数据保持。

## 协作

统筹指导/审查/QA/已授权现场集成；worker不root不写现网。只测新增/受影响功能，不例行全SHA。缓存/大陆可信源优先、总下载限速5MB/s。小轮本地提交，大进展验收后推工作分支，main不自动更新。
