# 当前状态

更新 2026-12-23（新加坡时间）。中央 `/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。
旧状态全文：[历史归档](coordination/history/STATUS-before-r34j.md)。历史“本地密码/emptyDir/Scratch”不是现网。
[R62 连接体验](reports/COORDINATOR-R62-PORTAL.md) 已上线。实测点击到终端执行命令，CPU 首开 25.63 秒、重开 13.56 秒，独占 T4 首开 32.80 秒、重开 21.66 秒。
[R61 网盘导航](reports/COORDINATOR-R61-CLOUD-NAV.md) 已上线，文件、公共库和论文归档可从顶栏返回实验室门户。五账号 114 组布局和跳转检查通过。[R59 Cloud](reports/COORDINATOR-R59-CLOUD.md) 目录上传、重试、论文详情对齐和角色回归通过。论文与公共库写入在隔离环境验收。
[R60 连续启动和训练交接](reports/COORDINATOR-R60-RESTART.md) 三账号启用。标准 CPU、个人镜像、独占 T4 连续启动到可见入口实测 21.26、13.75、11.27 秒。独立训练收卡后重开 12.1 秒。冷启动遇到存储退出窗口仍有超过 30 秒的个例。
[R59 门户与个人存储展示](reports/COORDINATOR-R59-PORTAL.md) 已上线。四个账号完成 182 组页面检查，正式页已实建 CPU、启停和验证持久化。
[R57 正式单账号](reports/COORDINATOR-R57-LIVE.md) [双节点准备](reports/COORDINATOR-R57-READY.md)后，正式 Policy、r44qaabf396 个人镜像、门户和 Coder 浏览器实建通过（24.3 秒），终端与 Jupyter 都能复用依赖，试点工作区已清理。先保留原活动模板，新上传未开放，连续重启 52.5 秒。[临时维护](reports/COORDINATOR-R57-MAINTENANCE.md) 四台原连接仍在，项目结束时执行 maintenance.py --stop 并核对四台回执。
[R58 GPU 任务](reports/COORDINATOR-R58-LIVE.md) 已向 R44、r22a、r22b 上线。门户和新模板中的 `lab train` 可提交单卡 T4 任务，CPU 工作区可独立停机。实测撤权、超时、取消、成功与失败均回收。13 个学生工作区保持原状。
[R56 学生验收](reports/COORDINATOR-R56-STUDENT.md) T4 实训、Cloud 交换、重启恢复、回收通过。公共库发布和论文归档写入在隔离环境通过。环境申请表必填标识和版本解析待修，尚无学生自助镜像导入。
[R55 已上线](reports/COORDINATOR-R55-REVIEW.md) 三个基础环境已发布，r22a、r22b 和 R44 读取通过。正式门户 VS Code 实建、连接、删除和额度释放通过。T4 选项和受限账号拦截通过，未实建 GPU。
[R54 存量升级](reports/COORDINATOR-R54-EXISTING.md) 现有 14 个工作区已全部使用最新版，1 运行、13 停止。门户镜像目录接口现场 404，待上线。GPU 重启调优留到最后。
[R54 在线包源和重启](reports/COORDINATOR-R54-ONLINE.md) 已切换 CPU、T4 模板。r22a、r22b 新版工作区可直接 pip install。R44 CPU 和 T4 在线安装、重启验证通过。唤醒调整后 CPU 冷启动 19.76 秒、连续重启 12.57 秒。
[R53 单账号现场验收](reports/COORDINATOR-R53-PILOT.md) CPU 与 T4 离线安装、Jupyter 和重启持久化通过，显卡已释放。重启 38.80 / 49.54 秒。后续发布见 R54。[合流记录](reports/COORDINATOR-R53-REVIEW-03.md)。
[R53 环境管理基线](reports/COORDINATOR-R53-BASELINE.md) CPU 离线依赖、Home 环境跨重启、终端和 Jupyter 同包实测通过，自动化尚未上线。[四人并行任务](coordination/workers/r53/README.md)。用户要求功能默认好用，门户不靠提示规范学生操作。后续 UI 重构删去无关信息、重复说明和内部术语。
[R52 单卡实训](reports/COORDINATOR-R52-GPU.md) T4 训练、Cloud 下载、停机释放与模型恢复通过。首次 18.88 秒，重启 51.81 秒。公共库为空，NAS 训练和浏览器交互待验。
[R51 启动优化](reports/COORDINATOR-R51-STARTUP.md) 已上线。最终 CPU 冷启动 20.29、21.45 秒。密集启停遇到存储退避时仍可能超过 30 秒。


[R47 第二轮验收](reports/COORDINATOR-R47-REVIEW-02.md) 论文界面 d4924c2e 与门户 b4ef5f23 已发布。工作区 503 已轮换只读凭据，两个学生账号现场复测 200。 [只读凭据自动续期](reports/CODER-READ-RENEW.md) 已在 01 启用。

[R48 保存草稿和撤回已上线](reports/COORDINATOR-R48-LIVE.md)。[隔离联调](reports/COORDINATOR-R48-PAPERS.md)与正式环境只读验收通过。
[R49 个人存储方案](reports/COORDINATOR-R49-STORAGE.md) 已选 C。[4 卷日备和恢复](reports/COORDINATOR-R49-HOME.md)已验收。W4 详情对齐及 [W1–W3 交换区候选](reports/COORDINATOR-R49-REVIEW-03.md)已合流，35 项单测、17 项隔离联调通过。尚未发布。[现有 NAS 将不同 UID 映射为 99](reports/COORDINATOR-R49-NAS-UID.md)，交换区保持关闭。[调整稿](reports/COORDINATOR-R49-C-LONGHORN.md) 改用独立个人卷，NAS 配置不变，尚未实施。
[R50 第六轮验收](reports/COORDINATOR-R50-REVIEW-06.md) 本地合流 796a0d17，组合 9/9，模拟完整准入与 Kubernetes 服务端预检通过。[隔离双节点读写恢复](reports/COORDINATOR-R50-REVIEW-04.md)与[网络试验](reports/COORDINATOR-R50-PREFLIGHT.md)已完成。[发布权限与卷生命周期演练](reports/COORDINATOR-R50-LIFECYCLE.md) 已验证真实隔离换节点、两版恢复及初始化权限回收。[第八轮](reports/COORDINATOR-R50-REVIEW-08.md) 本地合流 c54b8a81，普通工作区身份隔离、卷更新、临时 RBAC 授权与撤权通过。[临时 webhook](reports/COORDINATOR-R50-ADMISSION-TRIAL.md) 六项通过并已清理。[镜像修复及 Cloud PHP 跨节点读写通过](reports/COORDINATOR-R50-PAIR.md)。[隔离 Nextcloud 双账号读写与撤权](reports/COORDINATOR-R50-NC-TRIAL.md) 完成。[撤权重试与真实 Coder 隔离联调](reports/COORDINATOR-R50-CODER-LIVE-TRIAL.md) 通过，卸载间隙仍可能短暂 500。[身份禁用与工作区停写](reports/COORDINATOR-R50-OFFBOARD.md) 隔离演练通过，正式单账号试点预检未通过。[第十一轮合流](reports/COORDINATOR-R50-REVIEW-11.md) aeb43561，先建卷后撤权及换卷保护通过。[隔离单账号试点](reports/COORDINATOR-R50-PILOT-11.md) 新镜像双节点、停写、清退回执丢失重试和模拟卷 NAS 恢复通过。[第十三轮合流](reports/COORDINATOR-R50-REVIEW-13.md) dc3925a1，W4 73 项、中央 4 项和隔离清退重放通过。[正式单账号预检](reports/COORDINATOR-R50-PILOT-14.md) Policy、Runtime、卷准入已部署，r44qaabf396 仅一条 pending 绑定，10 GiB Retain 卷已绑定。[第十四轮合流](reports/COORDINATOR-R50-REVIEW-14.md) 3c5e63e7 已修正 LimitRange 冲突，中央联调及部署预检通过。[正式单账号 Cloud 验收](reports/COORDINATOR-R50-PILOT-15.md) 原卷已 ready，DAV 在运行，验收账号两次 OIDC 读写和清退通过，目前无常驻挂载。[简化备份和试点模板](reports/COORDINATOR-R50-PILOT-16.md) 复用 Longhorn 日备，Home 与试点盘各保留 7 个恢复点，试点盘现场单副本健康。两次隔离恢复通过。[正式启动排查](reports/COORDINATOR-R50-PILOT-17.md) 02 助手已安装，Runtime 误拒组合挂载，DAV 常驻阻塞额度回收。现场已停止试点、释放预留、恢复 DAV，[第十七轮验收](reports/COORDINATOR-R50-REVIEW-17.md) 组合准入通过，[第十八轮合流](reports/COORDINATOR-R50-REVIEW-18.md) 94003a78 已调度 DAV 现场对象回放 3/3，Runtime 全包、镜像与服务端预检通过。[正式单账号试点](reports/COORDINATOR-R50-PILOT-19.md) Runtime 已上线，指定版本与普通启动双向读写、停机回收通过。[学生推广及启动排查](reports/COORDINATOR-R50-ROLLOUT-20.md) r22a、r22b、r44qaabf396 常驻开放，CPU 和 T4 默认模板已更新，已有工作区请择时更新。自动撤权未启用。

[四节点 Ready](reports/CONTROL-02-JOIN.md)。[应用迁移验收](reports/CONTROL-02-STAGE.md) 已通过。02 承载门户、Resources、Coder、Keycloak、Policy、三库与 Nextcloud（独立 PG16）。[02 正式 Web 网关、路由与论文准备](reports/CONTROL-02-EDGE.md)。四组 Web 域名已切到 .206。01 保留控制面、etcd、DNS、ACME、兼容网关、Tailscale 客户端、发布与归档任务。02 已接管 Tailscale 子网主路由，论文归档已上线。禁止重启 01 旧库或网盘容器。[备份](reports/CONTROL-02-BACKUP.md) 已启用，网盘迁移后首份日常备份在 02 隔离恢复通过。

## 当前优先级

[R47 发布记录](reports/COORDINATOR-R47-LIVE.md)。02 门户、Nextcloud 双向入口和旧版查看通过，01 新版接收与审计运行中。r22a、r22b 临时绑定 r45-teacher，r8-admin 可维护师生关系。待核验首篇正式归档回执、切换后日备和独立备份。Documents 位于 NAS 个人空间。

[R45 第十六次复审](reports/COORDINATOR-R45-SIXTEENTH.md)。W3 选主修复已通过，未发布。[Nextcloud 统一登录现场试点](reports/COORDINATOR-R45-NEXTCLOUD-STAGE.md) 单人验收通过。

1. **普通成员首次使用。** 门户候选 `80940562` 已通过三处个人磁盘跳转、Chromium、16 项回归、生产构建及回环静态预检。上次记录线上仍是 `86bddf1`。可单独准备门户镜像与现场核验。视觉改版后置。
2. **个人盘备份。** 周期观察已合入 `3c77b2e9`，默认关闭。备用副本零轮询、失租取消与重新获租、五组联合验收均通过。下一步核验试验账号、真实卷绑定和权限，再现场对照定时备份与成员门户结果。
3. **Nextcloud 统一登录。** 内网和 Tailscale 网关已切换，旧 4 个普通账号停用，管理员和历史资料保留。r22a、r22b、R44、r45-teacher 和 r8-admin 统一登录通过。教师测试账号已开通，r8-admin 已复核网盘管理、资料管理及教师组。W4 网盘入口已合入 b32888fd，未发布。W1 初始化及回退 f7ed09c5、W2 论文候选 3e9ddd09 已合入。公共库只读浏览已上线，五身份及两个实际工作区只读挂载通过。自动发布已上线，跨学生读取与两个运行中工作区哈希核验通过。[第十一轮网盘复审](reports/COORDINATOR-R45-CLOUD-11.md) 三项修复已合入 3794fd33。[第十二轮现场验收](reports/COORDINATOR-R45-CLOUD-12.md) 直接上传已上线，浏览器双库发布、跨学生读取及两个工作区哈希通过。五账号已清理 318 个原版示例，保留两份不同文件。旧上传区已退役，新账号样例已关闭，退役后双库与工作区复测通过。[第十三轮](reports/COORDINATOR-R45-CLOUD-13.md) 仅按发表年份管理已发表的小论文，不纳入毕业论文。[复审](reports/COORDINATOR-R45-CLOUD-13-REVIEW.md) W4 直达入口已合入 c1696c2d。[第十四轮复审](reports/COORDINATOR-R45-CLOUD-14.md) W2 年份流程与恢复修复已合入，七种异常和完整批次恢复通过。[第十五轮](reports/COORDINATOR-R45-CLOUD-15.md) 已合入 W2 回执展示。旧归档仅识别文本中的 20xx 年份，已在隔离环境验证年份转换和模拟归档回执。[论文归档](https://cloud.lab.apple1ab.site/apps/lab_papers/) 已开放，私有接收与审计定时器已启用。新版门户未上线。
4. **扩大试用前。** 核实开发依赖下载权限与到期撤回、普通学生 VPN 访问范围、证书续期及 Policy 只读凭据轮换。R43 的临时出网规则已撤回。按学生任务分别验收，校内 CPU 与个人盘无需等待公共资料或高级 GPU。

## 早期基础设施记录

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

**R35 单卡现场预检。** `r22a` 的 Longhorn 个人盘和 NAS 公共只读声明均已绑定，两节点各有 2 张 T4，已缓存试点镜像。旧版 Policy 实测能读到 4 张卡，仍缺可信调度标签验证，现网只有 CPU 池。[W2 修订](reports/W2-R35B.md) 与 [W5 联调](reports/W5-R35.md) 已合流到 `e34971d`。统筹复跑隔离 PostgreSQL 和 HTTP 回归，拒绝同标签混卡节点，兼容缺 GPU UUID 的旧响应，双节点纯 T4 正例通过。证据见 `target/prepare-gpu-pilot-r35/evidence/r35b-coordinator-results.txt`。

权限服务与资源服务已更新。门户资源接口返回 200，真实刷新确认 `tesla-t4-16gb` 的型号标签可信，容量 4 张、可用 4 张。`target/prepare-gpu-control-r35/checks/` 保留发布和刷新证据。官方 Coder 基于 `7366794d-748c-4b86-817e-19614186bb10` 临时发布受限模板，`r22a` 以 1 vCPU、2 GiB、1 T4 提交申请并取得一次性 Grant。首次构建在创建 Pod 前因 Coder 只读凭据返回 401 失败。凭据已用原三个只读 scope 续签 7 天，真实 Coder 用户、模板和构建参数读取恢复 200。试验工作区及模板已删除，Grant 已撤销，`r22a` 的原额度已恢复，临时 GPU 池已移除，个人盘 `READY`，CPU 活动版本保持不变。

**R35 单张 T4 已完成现场试跑。** W3 `9131353` 修复 Coder 构建参数，W5 回环实证及统筹 Terraform 5 项复测通过。现场先后排除旧凭据、清单过期、池标签缺失和 RuntimeClass 注入不允许的容忍。Policy 已启用每 60 秒自动刷新，两次观测确认持续更新。五个上周已成功退出的个人盘初始化 Pod 曾阻塞未创建实例的回收，清理前后 Home 的 PVC UID/spec 一致，旧预留由系统以 `never_created` 释放。

`r22a` 在 `lab-t4-02` 成功启动 1 vCPU / 2 GiB / 1 T4，实际 Coder 参数含 `gpu_type_id=tesla-t4-16gb`。Pod 只看到一张 Tesla T4（15360 MiB），PyTorch 2.7.1+cu128 的 CUDA 运算返回 285。个人盘写入和 NAS `/datasets`、`/models` 只读访问通过，VS Code Web 实际 HTTP 200。门户网页终端显示可用，JupyterLab 在本次采样仍启动中。节点分配显示 1 张，逐卡分配为 `unknown`。Policy 刷新后称可用 2 张，预期 3 张，运行中的单卡同时计入 Kubernetes 已分配和 Policy 活动预留，需修重扣。停止后同一预留由 `COMMITTED` 转为 `RELEASED`（`stopped`），总可用恢复 4。临时模板、池、工作区和 Grant 均已清理，原额度及个人盘已核对。计算节点临时池标签和 `nvidia` RuntimeClass 容忍均恢复原状。证据见 `target/prepare-gpu-pilot-r35e/evidence/`。

**GPU 后续候选复核。** [W5 验收](reports/W5-R35-GPU-REVIEW.md) 的原有对照通过，独立 RuntimeClass 准入及模板 5 项通过。统筹补测在 W2 `13e8f8b` 复现已提交预留的 Pod 已消失、外部 Pod 占 1 卡时可用量 3（应为 2）。W3 `ef074cb`/`36cf93f` 在初始化 Pod 的 PVC UID 不匹配、缺少 Home 挂载两个场景各发出一次释放请求（均应为 0）。证据 `target/review-r35-followup/{w2,w3}.log`。两项修订回各自 worker，等待 W5 补验，本轮未发布候选。

W2 `f8c3d35`、W3 `71ca8d3` 已通过上述原始负例。新增端到端复核发现：Resources 返回 `gpu_pods` 时成员资源接口 HTTP 503；节点实际分配 0 张、仅剩 1 条已提交预留时可用量 2（应为 3）。Runtime 仍会把存在正确 claim、但 `/home` 实际挂载 `emptyDir` 的 Pod 当作完成证据。节点标签脚本用真实只读 `kubectl` 输出回放时，把未设置池的 `<none>` 判为冲突。证据分别在 `target/review-r35f-coordinator/w2-public.log`、`w2-store.log`、`w3-mount-source.log` 和 `w3-label-script.log`。两份候选继续暂停现场发布。

W2 `6523f0e` 修复 HTTP 503 和空节点误扣，W3 `9170933` 修复挂载来源和空池标签，四项均已复测。统筹补正此前“另有外部 Pod”的样本，明确写入现场占用 `allocated.gpu_cards=1`，原版 `13e8f8b` 仍失败，新版通过。另测到实际仍在池外节点上的旧 Pod 会冲抵池内外部占用，4 张卡加 1 条旧预留及 1 张池内外部占用得到可用 3（应为 2）。证据在 `target/review-r35g-coordinator/accounting-review.log`。W3 已单独合入中央 `2ae31cb`，独立 RuntimeClass 服务端预检通过，Runtime 候选及模板离线包在 `target/prepare-control-r35g/`。合并时仅调和原有 Terraform 格式和新运行类断言。本轮尚未导入或发布，W2 需补同节点、同型号库存的去重边界，再交 W5 联验。

**R35H 发布准备。** W2 `dd61e65` 已合入中央 `9e0014b`。池外 Pod、空节点、同节点和外部占用对照，以及公开资源页兼容和只释放一次的用例均已独立复跑通过。证据 `target/review-r35h-coordinator/central-qa.log`。新版模板已导入现场 Coder 为预览版本 `280af49d-1a3b-4f6c-abc2-b037136728ee`，尚未发布。`target/prepare-control-r35h` 三个离线镜像与独立 RuntimeClass 的集群服务端预检通过，保护 14 个现有 PVC。等待用户一次导入，随后按 Policy、Resources、Runtime 顺序更新并复测单卡额度 4→3→4 与 CUDA。

用户已导入三张镜像，Policy `82a125ae…` 和 Resources `38b79cd9…` 已上线，资源页返回 200，Policy 核实 T4 总数/可用数为 4/4。Runtime 首次更新因打包保留 `0700` 导致非 root 用户无法执行，已恢复旧 Runtime `d277d384…` 就绪并核对 14 个 PVC。修复包 `target/prepare-runtime-r35h` 复用相同二进制并把 OCI 层的程序权限设为 `0755`，本机验收拒绝旧归档、接受新归档，集群服务端预检通过。等待导入一张修复 Runtime 镜像，独立 RuntimeClass 和新试点待后续执行。

**R35H 已发布，现场单卡回归通过。** 修复 Runtime `c141cf37…` 已上线，独立 `lab-nvidia-workspace` 使用 `nvidia` handler，旧 NVIDIA RuntimeClass 原配置已核对。`r22a` 在 `lab-t4-02` 用 1 vCPU、2 GiB、1 张 Tesla T4（15360 MiB）完成 PyTorch CUDA 运算，结果 285。成员资源页正常，节点已分配 1 张，Policy 可用量实测 4→3→4。JupyterLab 和 VS Code Web 的成员直达页面均返回 HTTP 200，网页终端由门户报告就绪。个人盘读写及 `/datasets`、`/models` 只读访问通过。停止作业成功后预留自动 `RELEASED`（`reclaimed`），临时工作区查询 410，临时模板、池、Grant 和节点池标签均清理，原额度已恢复。14 个 PVC 的 UID/spec、成员个人盘 READY 和 CPU 活动版本已核对。GPU 池暂未向普通用户开放，逐卡分配状态仍为 `unknown`。证据 `target/prepare-gpu-pilot-r35h/evidence/`。

**R36 逐卡归属已上线。** 两计算节点共四张 T4 的逐卡状态可见。单卡现场验证的 Pod 内 GPU UUID、采集器和权限接口一致。0% 利用率仍显示已分配，本人与管理员可见名称，另一成员只见分配状态。试点清理后空闲卡恢复四张，CPU 模板入口 HTTP 200，个人盘 READY。生产门户已发布 GPU 等级与 CPU 创建入口。节点 socket 为一次性授权，kubelet 重建后需复核。详见 [R36 现场验收](reports/COORDINATOR-R36-LIVE.md)。

**R37 已发布。** `lab-gpu-t4` 与标准 GPU 池均已启用，首批 `r22a`、`r22b` 各 1 张 T4 基础额度，仍经管理员审批。已用两个账号实际启动，CUDA、只读 NAS、逐卡归属和可用量 4→3→4 通过。两个临时工作区及测试 Grant 已清理。见 [R37 现场验收](reports/COORDINATOR-R37-LIVE.md)。采集恢复、私有 OCI registry、远程入口另行推进。

**R38 已发布并通过真实 T4 验收。** 标准 GPU 按等级和时长申请，成员目录提供兼容环境。`r22a` 实测获批、启动、CUDA、个人盘、只读 NAS 与停止，空闲卡数 4→3→4，已清理临时工作区及试验授权。高级 GPU 池显示暂未开放，CPU 活动版本已核对。见 [R38 现场验收](reports/COORDINATOR-R38-LIVE.md)。

**R39D 单卡门户已更新。** 通用申请页、标准 GPU 直达页与 CPU 创建入口均返回 200。标准 GPU 申请每次一张，只填时长和用途。见 [R39D 现场记录](reports/COORDINATOR-R39D.md)。

**R39G 现场实卡试点通过。** Policy 与门户已更新。`r22a` 申请四张、获批三张，在两台计算节点按 2+1 启用三张 T4 并完成 CUDA，第 4 张由授权上限拒绝。同账号跨节点双向 TCP 与两进程 NCCL 汇总通过。两工作区停止后账本归零，四张恢复可用，原额度、PVC 和默认单卡模板均已核对。试点版本已归档。推广前需统一 Runtime 的命名空间 GPU 配额投影，试点临时预算 4、授权 3 时配置曾显示 7。见 [R39G 现场验收](reports/COORDINATOR-R39G-LIVE.md)。

**R39 正式双卡已发布。** Policy `636de15a…` 就绪，`lab-gpu-t4` 默认版本为 `f2a85a93-8470-45fc-b038-b0ac1d83bcec`，环境 `r39-t4-dual-0ef48c8` 已发布。真实工作区在同一节点使用两张 T4 完成 CUDA 运算。临时账号额度 4 张、获批 3 张时，命名空间 GPU requests 和 limits 均为 4。试验停止后四张恢复可用，活动账本归零，测试授权撤回，原额度与命名空间上限恢复为 1。两名测试成员均通过新入口核对，旧单卡版本留作回退。见 [正式发布验收](reports/COORDINATOR-R39-RELEASE-LIVE.md)。

**R40 现场问题已复现。** 审批可签发超出账号上限的授权，导致创建再被拒绝。失败无绑定的工作区可触发门户列表 500，Coder 列表仍返回 200。暗色审批卡片和弹窗仍用亮底，等级申请及授权页仍显示旧规格。已准备 [修复和到期方案](coordination/workers/ROUND40-GPU-APPROVAL.md)。

**R40 已发布。** Policy `961397ba…` 和修正后的 Portal `84884063…` 就绪。首页、静态资源和审批队列现场核对通过。`r22b` 工作区列表从 500 恢复到 200，四条记录均通过分页核对，原失败记录仍标为失败。等级授权按卡数展示，审批会校验账号上限。审批动作和窄屏弹窗见隔离验收。见 [发布记录](reports/COORDINATOR-R40-READY.md)。

**R41 需求已明确。** 2026-12-08 现场核对 `r22b` 上限 1、已用 1、获批 1、可用 0。用户要求基础额度可直接使用，审批发放额度之外的临时卡数。到期回收仍依赖临时额度的工作区，保留个人盘。[方案与派工](coordination/workers/ROUND41-EXTRA-GPU-LEASE.md)

R41 候选 `d63169f` 的 [W5 隔离验收](reports/W5-R41.md) 通过三种到期场景，交换候选顺序后保留对象一致。统筹将同批两个真实 Policy 响应送入 Runtime，模拟 Coder 仅收到一次停止，模拟 Pod 消失前为 `stopping`，消失后为 `stopped`。证据 `target/review-r41-coordinator/r41j-w5-runtime-batch.log`。真实 Coder 工作区启停、实际 Pod 与个人盘仍待现场验证。现网 Policy 和 Portal 仍为 R40，Runtime 自动停止关闭。

**R41 到期规则收口。** 临时卡明确归属启用它的工作区构建。授权到期时，单卡借用或双卡混用的对应构建整体停止，释放以 Pod 退出为准。期间释放的基础额度可供下一次启动。旧候选曾按空出的基础额度自动保留借卡构建，该分支需按 [更新后的派工和判据](coordination/workers/ROUND41-EXTRA-GPU-LEASE.md) 修订后再联合验收。

**R41O 单卡试点实卡通过。** W2 `fb7cf10` 实际启动拒绝七类非法账号范围，双账号 HTTP 复测确认专用凭据只读、核验测试账号。独立 Coder/Policy 在 `lab-t4-02` 上两次验证到期只停借卡工作区 B，基础卡工作区 A 的原构建和 Pod 继续运行。第二次采集确认 B 的 T4 已归还，A 同时仍持有原卡。试点资源已清理，现网仍使用原部署。见 [R41O 实卡报告](reports/COORDINATOR-R41O-PHYSICAL.md)。

**R41 已合流并完成上线准备。** 候选 `86bddf1` 的两组补充实卡通过。双卡工作区到期后整体停止，一次 Coder stop，归还两张 T4。基础卡提前释放后，借卡工作区仍按原到期时间停止。两组均确认 Pod 退出后释放预留，试点清理后四张 T4 空闲。Policy、Runtime、Portal 镜像已构建，三个 Deployment 的镜像替换均通过服务端 dry-run。隔离数据库验证旧 Policy 可以在 schema 30 上回滚启动。现网镜像和自动停止开关仍保持原配置。见 [R41 实卡复验与上线准备](reports/COORDINATOR-R41-RELEASE-READINESS.md)。

**R41 已上线，自动停止仅限试点。** `86bddf1` 的 Policy、Runtime、Portal 已就绪。Policy schema 29 生产备份在独立 PostgreSQL 18 实际恢复成功，更新后 schema 30。生产 `r22b` 实卡复测中，到期只停借卡 B，基础 A 的原 Pod 持续运行，B 的账本和 T4 均释放。验收清理后四张 T4 空闲，现有 `r22a` CPU 工作区保持原构建。独立停止器仍只绑定本次试点构建。门户对已停止借卡工作区缺少「已释放」字段。见 [R41 上线记录](reports/COORDINATOR-R41-LIVE.md)。

**R41R Policy 已上线。** 产品 `1d854ca`，控制节点导入一个镜像，Policy 就绪，数据库 schema 30。`r22b` 实际 OIDC 登录后，原借卡工作区仍为 `stopped`，现网列表返回 `released`。以该真实响应渲染门户工作区页面，显示「临时额度：已释放」。两个 Runtime 部署与运行中的工作区 Pod 均未变更。见 [R41R 验收及上线记录](reports/COORDINATOR-R41R-RELEASE-READINESS.md)。

**R40 单卡准入与规格复核。** `r22b` 标准卡基础额度 1、已用和预留均为 0，R40 `basic` 仍要求批准。Coder 实际构建日志确认单卡请求（1 vCPU、2 GiB、1 卡）与双卡请求均为 `GRANT_EXPIRED`，R41 基础卡无需授权的 Engine 用例再次通过。未通过的构建未取得本次规格。已停止的 CPU 工作区上次成功启动记录仍有 8 vCPU、16 GiB，当前停止构建与启动构建 ID 不同，现网门户 `spec` 为空。产品待区分本次配置与上次确认的配置。

局域网文件传输、校外可选 Tailscale 和跨工作区训练均已列入 [工作区连接与多卡训练需求](requirements/workspace-connectivity.md)。

**工作区出网现场核对。** 当前运行的 `r22a` CPU 诊断工作区内有 `curl`、`git`、`codex`、`claude`、`dsh`。公网域名能解析，GitHub、npm 及三个 Agent API 的 HTTPS 连接均超时，Git HTTPS `ls-remote` 也超时。该命名空间网络规则只允许明确的内部出站，通用公网 HTTPS 尚未放行。控制节点直连 npm 200、DeepSeek 匿名请求 401，OpenAI 直连超时、Anthropic 匿名请求 403，放通后仍需分别实测各 Agent 的实际登录或调用。门户与 OIDC 发现接口返回 200，三节点 Ready，两个 Longhorn 备份目标均可用。本轮只读检查，未改网络策略。

出网试点候选 `8621313` 已通过 [W5 独立预检](reports/W5-WORKSPACE-EGRESS.md)，规则仅命中唯一 CPU 测试 Pod，服务端试算通过且确认无对象创建。统筹在 `80b35a0` 修正探针使用工作区已有的系统 pip，六个单测通过。放行前复跑 DNS 成功，HTTPS 下载、Git 克隆、PyPI 下载仍失败，探针返回 1。证据 `target/review-workspace-egress/baseline-with-pip.json`。

**单工作区出网试点完成。** `r22a/blush-mollusk-13` 直连 `curl`、Git 浅克隆和 pip 下载均通过，试验规则已撤除，原网络策略核对一致。三个 Agent 可启动查看版本。OpenAI 端点直连超时，Anthropic 匿名 403，DeepSeek 匿名 401，实际模型调用待测试账号。现场无第二个运行工作区，其他工作区隔离通过策略检查。见 [试点报告](reports/COORDINATOR-WORKSPACE-EGRESS-LIVE.md)。

**逐卡分配已恢复。** 两台节点均完成采集器专用组权限修复并启用自检定时器。采集器两次核对均能写入 kubelet socket；新门户以成员身份读取，两节点各 2 张 T4，4 张均为未分配。CPU 工作区 `blush-mollusk-13` 仍运行。W4 提交 `8bb87bb` 在现场 HTTP 200 且用量体为 `unavailable` 时仍渲染「实时观测 —」，待修正后冻结 W5 验收版本。见 [派工](coordination/workers/GPU-RECOVERY-PORTAL-CHECK.md)。

**公网证书域名切换。** Caddy 已在 `192.168.1.205:443` 为 `coder.lab.apple1ab.site`、`idp.lab.apple1ab.site`、`*.apps.lab.apple1ab.site` 服务。CoreDNS 内网转发已生效。现有 Keycloak realm、Coder 和 Policy 已切新地址，两名测试账号真实 OIDC 登录后 Coder 与 Policy 身份一致。工作区仍在线，网页终端、JupyterLab、浏览器 VS Code 的入口均返回 HTTP 200。R40 门户新域名镜像 `198c9538…` 已发布。使用现场身份配置完成 Coder 和 Keycloak 退出，两侧会话失效，再登录需输入凭据。证书到期为 2027-03-09 15:06 SGT，自动续期尚未核实。见 [现场报告](reports/COORDINATOR-PUBLIC-DOMAIN.md)。

**旧域名复核。** 新入口证书链有效。旧候选域名仍由 DNS 和网关服务，Keycloak 保留旧回调，旧 CA 仍被集群信任。活动 CPU/GPU 模板以及运行中的 `blush-mollusk-13` 仍有旧主机配置。见 [退役核对](reports/COORDINATOR-PUBLIC-DOMAIN.md)。

**R42 新域迁移与旧入口退役完成。** 两个活动模板已切换，`blush-mollusk-13` 的 Pod 和个人盘在旧入口撤除期间保持运行。12 个旧版工作区已开启下次启动自动更新，原构建和状态保持。新版 T4 单卡 CUDA 实测通过并释放试验卡。旧候选域名、私有证书、OIDC 回调、Policy Origin 和三台节点的 `10.0.0.179` 兼容服务已退役。新域登录、退出、网页终端、VS Code Web、JupyterLab 和 Coder SSH 在退役后均通过复测。桌面 VS Code 已开始下载服务端。见 [现场记录](reports/COORDINATOR-R42-LIVE.md)。

**远程入口盘点。** `hs.apple1ab.site` 解析到 VPS。控制节点和 `win-test` 都在线，从控制节点到 `win-test` 的 Tailscale 直连实测回包 1 ms，校外反向连通待验。`8443` 在默认 Go TLS 下 `/health` 返回 200。OpenSSL 携带正确 SNI 时被重置，省略 SNI 且仍校验主机名及证书链时 `/health` 返回 200。Go 仅提供 X25519 时也出现重置。已定位到与握手内容相关，仍需 VPS 本机对照定位重置来源。控制节点仍宣告 `192.168.1.0/24`，学生实际访问范围待验。当时的门户与身份发现接口均返回 HTTP 200，网关只监听 `192.168.1.205:443`。

## 现网基线

- 官方 Coder 2.38.7/OIDC，独立持久 PG、Policy/Runtime/Resources 和中文门户。Coder 与身份服务使用 `coder.lab.apple1ab.site`、`idp.lab.apple1ab.site`，均指向 `.205`。用户从 [实验室门户](https://coder.lab.apple1ab.site/lab/) 登录。
- Policy `ecdae6a8…`（R41R）、Runtime `e0452aad…`、Portal `4fb5a70c…`（R41），Resources `47753f55…`、GPU collector `30bc454c…`（R36）。Policy schema 30，管理员盘已实际迁移并完成整卷备份。共享 Runtime 的自动停止关闭。
- 活动模板版本为 CPU `28edbfaf-bc09-44ac-8611-8ad4d84d432d`、T4 `28c86232-05e0-49d3-89a7-5e6ac77e898f`。12 个指定旧工作区下次启动时自动更新。
- 个人盘容量为 r8-admin（UID 10000）100 GiB、r22a（UID 31011）1 GiB、r22b（UID 31012）100 GiB、R44 普通验收账号 1 GiB。Longhorn 1.13 V1 单副本 RWX，Retain，可扩容，数据在计算节点的 `/data/longhorn`。停止或删除工作区均保留个人盘。NAS 公共目录 `/datasets` 和 `/models` 只读。Scratch 未启用。
- 三节点 Ready，两计算节点各 2 张 T4。外部 NAS `.201`，NFSv4.1 `/nas`，实测约 28.61 TiB。个人盘备份目标 `nas-main` 实测可用，路径 `192.168.1.201:/nas/longhorn-backup`，已完成实际备份及独立恢复试验。`default` 指向同一 NAS 上的旧备份归档目录。现行地址见 `deploy/platform/network-current.json`。
- CPU 按现有额度直接创建。标准 GPU 基础额度内直接使用，额外卡数按等级、数量和时长审批。到期自动停止仍限指定试点。当前每台计算节点两张 T4，单工作区最多两张。`r22a`、`r22b` 的账号额度各为一张。公网入口、Tailscale 自动接入及私有 registry 尚未部署。

## 协作

**R43 小范围开放验收包已合流。** 固定版 `3f4d42b` 的出站探针、两种渲染、服务端试算及 shell 检查通过。[统筹复测](reports/COORDINATOR-R43-REVIEW.md)与 [W5 验收提示词](coordination/workers/R43-W5-JOINT.md)。后续 CPU、GPU 和 Windows VPN 现场对照见下文。

**R43 CPU 出网试点完成。** 独立复测固定版通过。`r22a/blush-mollusk-13` 在 `lab-t4-02` 放行期间通过 `curl`、Git 浅克隆及 pip 下载。试点已撤回，原规则及工作区 Pod 保持。见 [CPU 现场对照](reports/COORDINATOR-R43-REVIEW.md#cpu-工作区出网实测)。

**R43 `win-test` VPN 访问通过。** 开启 VPN 后门户、IdP 和应用通配域解析到 `.205`，系统 TLS 通过，`r22b` 登录后在网页终端和 VS Code Web 均实际执行 `pwd`。关闭 VPN 后三个域名均无法解析。见 [Windows VPN 和网页应用实测](reports/COORDINATOR-R43-REVIEW.md#windows-vpn-和网页应用实测)。

**R43 GPU 出网与账号对照通过。** `r22b` 单卡 CUDA 和临时放行期间的 `curl`、Git、pip 已实测，`r22a` 的出网保持受限。策略撤回、试验工作区删除、T4 释放均已确认。`dsh headless` 可用，DeepSeek 授权调用待测试 Key；Codex 和 Claude Code 代理暂缓。可准备内网小范围试用，首个新成员开通流程待实测。见 [GPU 现场对照与内测判断](reports/COORDINATOR-R43-REVIEW.md#gpu-工作区出网与隔离实测)。

**R44 普通成员现场验收通过。** W5 证据对应 `9c6e344`。`r44qaabf396` 实际 OIDC 登录、1 GiB Longhorn 盘开通、1 vCPU/2 GiB 工作区启停均通过。测试文件从 `lab-t4-01` 写入、在 `lab-t4-02` 重启后由同一 PVC 读回。最终两条预留均释放。高级 GPU 池仍因无登记设备而关闭，规则回归通过，实卡待接入。见 [R44 现场报告](reports/COORDINATOR-R44-LIVE.md)。

统筹指导/审查/QA/已授权现场集成；worker不root不写现网。只测新增/受影响功能，不例行全SHA。缓存/大陆可信源优先、总下载限速5MB/s。小轮本地提交，大进展验收后推工作分支，main不自动更新。
