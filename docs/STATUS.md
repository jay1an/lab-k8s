**GPU离线验收完成，等待两compute准备镜像。** [本轮复核](reports/COORDINATOR-R34G-ACCEPTED.md)、[导入说明](../deploy/candidate-artifacts/r33-gpu-pilot/IMPORT.md)。W5内核只读根/工具入口通过；两条阻断已按实际Agent环境及私有containerd实导入闭环。现有10.79GB归档复用，无新下载；用户在终端各导入一镜像后继续准备单T4联合试点。尚未实际GPU运算、Grant或新模板发布。

**管理员源盘为空，迁移控制6/6通过。** 用户元数据已保存，保留10000:10000/100GiB/管理员角色；简化为受限空盘切换，不做通用文件复制或临时扩额度。新身份登记是实际前置。候选3324fb0已合流，只需[原W5 R34H短验](coordination/workers/R34H-W5-empty-admin-review.md)，可与GPU镜像准备并行；W1–W4暂无新活。真实迁盘、旧成员/试验删除、备份转NAS和旧地址停用仍未执行。

**R34原四项通过，只续中止与卷交接。** [W2 R34G](coordination/workers/R34G-W2-abort-task-fencing.md)清理中止后残留任务/租约，[W3 R34G](coordination/workers/R34G-W3-volume-handoff.md)修先验证旧绑定再解除门控、真实后端卷创建和复制证据。两者可与W5同时开始，W3最终接W2。未接受的迁移产品未合流，真实数据和旧路由保留。已向用户请求一次控制节点sudo只读元数据盘点，worker修订可继续；小轮本地提交。

**R33G：W3已通过合流，GPU仅原W1续做最终镜像。** [复核](reports/COORDINATOR-R33G-REVIEW.md)。中央配置2/2、最终render→check2/2、重新产生W2实际回复后的完整Handler目标均过。W1已定位两个Python环境的包路径不同，缓存Torch并未丢失，诊断中两者可同时导入；仍待[原W1完成实际入口与HTTP检查](coordination/workers/R33H-W1-python-environments.md)。无需新worker，GPU的W5验收等完整镜像。尚未导入/开放真实GPU或改用户工作区。

**R34清理范围已确认，原W2/W3开始准备。** [名单与顺序](coordination/LEGACY-NAS-CLEANUP-R34.md)。保留r8-admin管理员，将其100GiB个人盘迁入Longhorn；删除r8-member及无用试验遗留。现有开通接口不支持直接迁移backend，因此[W2准备受控迁移入口](coordination/workers/R34-W2-admin-home-migration.md)、[W3准备复制与退役包](coordination/workers/R34-W3-legacy-nas-operation.md)可同步开始，W3最终接W2；原W1GPU独立。W5等两者合流再短验，W4无活。仍有9旧NFS PV及control旧备份目标，兼容路由最后再停。源码默认已更正，现场尚未删除/迁移/apply；r22a/r22b盘、实例与管理员角色保持。小轮本地提交。

**R32H新监控模板已发布，现有工作区保持运行。** [现场结果](reports/COORDINATOR-R32H-LIVE.md)。新active为9d821070，变量/五参数未变；24PVC、配额及原B工作区UID/build均保持。W5唯一非登录发现阻断已按完整启动环境补测关闭，无需返工；当前镜像curses只读导入通过，无镜像导入或服务重启。用户保存后自行停止→更新模板→启动，再运行workspace-status；普通确认不替用户启停。真实新实例TUI/GPU仍待用户验收，所有worker暂无新任务。Tailscale仅校外可选方案，未安装/开公网；小轮只本地保存。

**R29管理员个人磁盘修订已上线。** [现场结果](reports/COORDINATOR-R29-LIVE.md)。Policy/Portal 已更新就绪，正式新资产验证通过；管理员和两名试点成员同卷用量及采样时间一致，个人盘仍 READY，匿名/成员权限限制正常。页面统一个人磁盘并修正历史任务状态，20份PVC及两个运行工作区保持。

**R28 helper更新完成，已验证后续调用可见。** [现场结果](reports/COORDINATOR-R28-LIVE.md)。实际安装文件10项边界复测通过，Coder挂载已看到新版本；对旧占用释放中的精确冲突自动等待最多90秒，其它拒绝不放行。未重启服务或工作区，20份PVC与两个运行Pod保持，Jupyter仍正常。无需新的终端操作，所有worker本轮完成。

**R28F已验收，等待控制节点替换一个helper文件。** [结果与命令](reports/COORDINATOR-R28F-READY.md)。合流制品10项边界、原3目标与安装器3项通过；单文件包及备份已准备，默认预检通过。用户终端sudo安装后即可对后续启动生效，不需镜像导入或重启任何服务/工作区。当前blush/Jupyter正常，所有worker暂无新任务。

**R28等待重试主要逻辑通过，仅原W2补总超时边界。** [复核](reports/COORDINATOR-R28-REVIEW.md)、[短提示词](coordination/workers/R28F-W2-total-deadline.md)。原3目标和新增9项通过，发现窗口到期后仍可能发请求/接受迟到200；只修这一项。当前工作区/Jupyter正常，本轮未更新现场helper，无需用户终端操作，不用新worker。后续只替换一个helper文件，无需重导镜像或启停工作区。

**blush更新启动冲突已恢复，Jupyter真实入口已验证。** [现场结果](reports/COORDINATOR-R27-RESTART-RECOVERY.md)。停止后旧额度异步回收约70秒，用户过早启动被安全拦截；确认自动释放后统筹仅重试原2CPU/4Gi，新版本已运行，Jupyter/VSCode健康，实际Coder HTTPS页面与API均200。个人盘与另一工作区保持，无手工清账。后续只原W2补helper短暂冲突的有界等待，不需新worker，当前blush继续运行。

**R27门户文案已上线，Jupyter模板已就绪。** [现场结果](reports/COORDINATOR-R27-LIVE.md)。资源卡现在只显示资源配置与辅助说明，正式新资产及两账号登录/接口已验证；20份PVC及两份运行Pod保持。blush仍旧模板，Jupyter仍未配置，须用户保存后择时停止、更新、启动再验证入口；没有自动重启。所有worker暂无新任务。

**R27验收通过：Jupyter模板已发布，门户文案待单镜像更新。** [结果与准确命令](reports/COORDINATOR-R27-READY.md)。新环境才有Jupyter，旧VSCode环境保持；两身份只读根下Jupyter实际启动及4个HTTP检查通过。blush没有被重启，需用户择时更新模板才有入口。门户小包已构建、部署预检通过，控制节点导入count1后只更新Portal；计算节点不用再导入。当前20份PVC与两份运行Pod保持，所有worker暂无新任务。

**R27：新工作区已运行，资源文案与Jupyter入口各交原W4/W3修订。** [现场核对](reports/COORDINATOR-R27-INTAKE.md)。blush使用正确新环境，VSCode正常，CPU/内存请求及上限均2vCPU/4Gi；固定“已分配”说明会移除，当前不显示实时用量。Jupyter已安装但未配置Coder app，按环境接入口；两任务可同时发、无依赖，不用新worker或重导镜像。本轮未部署或启停工作区。

**R26新模板已启用，两台计算节点均已确认新镜像。** [现场结果](reports/COORDINATOR-R26-TEMPLATE-LIVE.md)。默认环境`cpu-dev-diagnostics-r26`包含开发与网络诊断工具，旧环境保留。20份PVC和两份现有工作区未动，旧实例不会自动获得新镜像。新镜像真实工作区运行、Jupyter网页入口与网络连通仍待下一步验证；没有自动启停工作区或放开网络。所有worker暂无新任务。

**R26控制服务已上线：门户配色与CPU池小修、Runtime目录初始化更新已发布。** [现场结果与下一步命令](reports/COORDINATOR-R26-CONTROL-LIVE.md)。两成员登录及接口正常，20份PVC和两份运行工作区原样保留、连接在线。下一步在控制节点终端给两计算节点导入同一开发镜像，各count1；之后接新模板与网络联合验证。目前Policy/工作区模板仍旧，网络未apply，不会自动重启用户工作区。所有worker暂无新任务。

**R26H：验收通过、修订合流，等待控制节点导入两个镜像。** [结果与准确命令](reports/COORDINATOR-R26H-READY.md)。启动锁/并发/不可读及原目录目标复测通过；新Runtime/Portal与生产构建、离线模板校验、两服务实际部署预检已备。20份PVC和两份运行工作区保留。用户终端导入count2后统筹更新两个控制服务；计算节点镜像、新模板和网络随后联合，当前未发布、不启停工作区。所有worker暂无新任务。

**R26F：镜像、界面与网络准备已通过，只剩W3目录并发/不可读处理。** [结果](reports/COORDINATOR-R26F-REVIEW.md)、[原W3短提示词](coordination/workers/R26G-W3-shared-home-concurrency.md)。私有containerd已验证原OCI固定引用；W5只读根/两UID/loopback过，测试GID范围覆盖有效，无需改主机。共享盘启动探针撞名及不可读目录误判空已复现，未发布有缺陷版本。其他worker无新任务，现网仍R25。

**R26G：目录原两项修复已通过，原 W3 仅剩启动锁释放。** [复核](reports/COORDINATOR-R26G-REVIEW.md)、[短提示词](coordination/workers/R26H-W3-release-startup-lock.md)。中央五项目标全过；新增实际 inline 启动哨兵发现修复锁仍带进 Agent 阶段，须限定作用域并释放。W1/W2/W4/W5 无新任务，镜像/UI/网络已过部分不重做；W3 修后再合流。现网 R25 未改，不启停现有工作区，不导入/发布或改网络，保数据与原报告。

**R26审查：镜像已收到、界面主体通过；W3/W4定点修与W5镜像验可并行。** [结果与顺序](reports/COORDINATOR-R26-REVIEW.md)。W3旧Home启动入口和UDP/输入校验仍缺，W4只余CPU卡GPU页脚；W5先验固定镜像的真正只读根和无特权ping，不需先改主机。W1/W2无新任务，不新增worker。当前未部署新服务/镜像/网络、未启停工作区。

**R26：已修r22b当前dev权限，开发镜像/网络及两处界面问题进入定向准备。** [现场事实与发送顺序](coordination/workers/ROUND26-DEVELOPMENT-NETWORK.md)。原W1/W3/W4可同时接提示词；W3目录先交、不等镜像，最终镜像接线等W1；W4独立，W5后置，W2无新活。用户新建两个工作区正运行，不启停；两盘已能采集fresh，旧a2首采集计划不再执行。现网尚未放开外网/ICMP或部署VPN，退出页白底与CPU池GPU字段已复现，当前版本仍R25。

**R25已上线：配色和用量保存功能发布，真实首采集待启动选择。** [现场结果](reports/COORDINATOR-R25-LIVE.md)。数据库已备份、0025表已创建，Policy/Portal均Ready，线上新HTML/JS/CSS与正常用户接口验证通过；20份存储卷保留。当前工作区仍全停止且没有首份指标，所以用量仍未知，未填假0。已具体询问是否启动新版a2采集，尚未执行；请强制刷新验收配色，所有worker无新任务。

**R25 W5验收通过，更新包待一次终端导入。** [结果与准确命令](reports/COORDINATOR-R25-READY.md)。Policy/Portal两个缓存镜像与正式构建、20份存储卷保护及真实部署预检通过。导入后统筹先备份数据库再更新服务；当前尚未上线，不改网关或启停工作区。所有worker无新任务，真实用量首采集仍单独待用户选择。

**R25F修订复测通过，已合流，现仅原W5定向验收。** [结果](reports/COORDINATOR-R25F-ACCEPTED.md)、[W5提示词](coordination/workers/R25-W5-integrated-acceptance.md)。上次4个磁盘故障回退、1个节点提示用例及4项配色全过；完整合流ref21ba61c。W1–W4无新任务，不新增worker。尚未发布或迁移真实库，也未启停工作区；线上R24G保持。

**R25验收：原W2/W4只需并行定点修订，W5暂不开始。** [结果与复现](reports/COORDINATOR-R25-REVIEW.md)。配色4项、12UI及两项数据库主流程通过；W2四种故障仍丢已存用量，W4去重误隐藏计算节点不可接收状态。两份R25F提示词已备，不重做已过主题/截图/旧矩阵。尚未合入/部署新产品或启停工作区，线上R24G保持。

**R25用户反馈：资源页白底浅字已复现，磁盘仍无首份指标。** [分工/顺序与真实待办](coordination/workers/ROUND25-USER-REVIEW.md)。原W2/W4提示词已备，可同时发；W2补停止后最后用量持久化，W4补资源/连接卡配色和生命周期说明；W5等双方合流后只验本轮。当前a1/a2已由用户停止，Home仍READY，不沿用上轮running口径；新版a2启动采集计划已备并询问用户，尚未执行。未部署新代码/修改个人文件。

**R24G 已上线，进入用户页面验收。** [现场结果](reports/COORDINATOR-R24G-LIVE.md)。新版门户、Coder常用界面中文与Runtime修订已发布，线上资源与正常成员接口检查通过；两个工作区继续运行、Agent在线，20份存储卷和两个运行Pod保持。中文无Scratch模板已生效。请强制刷新页面验收；旧运行实例的磁盘用量仍待择时更新模板并重启一个实例后验证，本轮未操作。全部worker无新任务，下方待终端/发布为历史。

**R24G：全部 worker 已验收，合并发布包待一次终端执行。** [验收与准确命令](reports/COORDINATOR-R24G-READY.md)。中文共享参数组件、实际入口资产和桌面/窄屏候选截图已核实；7项入口/失败恢复检查及两服务真实部署预检通过。`target/prepare-ui-r24` 一次导入 Runtime/Portal 并安装 Coder 中文界面，终端完成后统筹更新两服务。尚未上线；两个运行工作区和20份存储卷保持，不自动更新重启实例。所有 worker 无新任务；旧R24F缺交付描述已关闭。

**R24F：Portal主题/交互已接收，等原W4补Coder中文交付后统一发布。** [本轮结果](reports/COORDINATOR-R24F-REVIEW.md)。两项配色检查、7+14页面回归及正式构建通过，Runtime/Portal缓存镜像已准备但未导入/部署。Coder共享Immutable/URL Autofill仍英文，资产混多轮入口/旧map，报告截图文件未交到共享路径，只原W4收口，其他worker无新活。中文无Scratch模板e283已上线，运行工作区/盘/预算保持，不重启或重跑旧矩阵；实际磁盘用量仍待择时更新实例。

**R22K：CPU试点真实连接通过，进入用户网页验收。** [实际结果与边界](reports/COORDINATOR-R22K-LIVE.md)。新网关/模板已生效，Agent connected；普通用户SSH、真实网页终端命令、VS Code Web owner页面及跨用户404均过。三测试实例全停止、六预留自动释放，Home/文件/NAS备份保留。可用r22a启动r22-home-a1验收页面；旧工作区先正常更新模板再启动。全worker本轮无新任务，不重复已过矩阵；GPU/Jupyter/自动备份与通用新用户CA自动配置仍后续。

**R22K：网关修复复测通过，待导入一个 Runtime 镜像。** [准确步骤](reports/COORDINATOR-R22K-READY.md)。已准备仅改Runtime网关配置的更新包，八份PVC保护及真实dry-run通过；同模板的新版本 e4438569…已实际导入成功，唯一网关变量改为192.168.1.205，尚未激活。终端导入后统筹发布、激活并用已有测试工作区验证Agent真连接，不新增worker或重做已过存储/NAS矩阵。

**R22J 现场：个人盘与手动备份已跑通，Agent 连接仍待修。** [实际结果](reports/COORDINATOR-R22J-HOME-TRIAL.md)。两新 Home 1/2Gi READY，三 CPU 容器跨节点共享读写/身份隔离、停止重建保文件和手动新 NAS 备份通过；测试实例已全部停止，四预留自动释放、占用归零。三个 Agent 未连，存储验证明确按 storage-only 执行，不能宣称用户终端可用。只给[原 W3 修旧网关接线](coordination/workers/R22K-W3-workspace-public-gateway.md)，其他 worker 无新轮；旧 Home/NFS/default/兼容路由保留。

**R22J：观察已调度 init 的修复复测通过，单 Runtime 包已准备。** [结果与终端导入命令](reports/COORDINATOR-R22J-READY.md)。缺失才创建、已有 Running/Succeeded 不重复 PATCH、错 PVC 不采用及默认时钟回归通过；新镜像、八份 PVC 保留和真实部署 dry-run 通过。等控制节点终端导入一个镜像后，统筹直接发布并观察现有 Home 任务，继续已授权 CPU/手动 NAS 备份。当前尚未发布本次修复，不新增 worker 或重复确认。

**R22H 已上线：真实 init 成功，完成回报仍需一个控制流程小修。** [现场记录](reports/COORDINATOR-R22H-LIVE.md)。Runtime 新版 Ready；r22a init 在 t4-02 以31011实际写删并 exit0，但下一轮重复 apply 已调度 Pod，因 nodeName 准入403阻断上报，两 Home 仍 PROVISIONING。只给[原 W3 先读后建小修](coordination/workers/R22J-W3-observe-existing-init.md)，统筹直接复测，无新 W5 轮次。现有数据/任务/配额保留，CPU/用户手动备份尚未执行；沿用已授权范围继续，不重复确认。

**R22H：修复通过，单 Runtime 更新包已准备。** [结果与准确终端命令](reports/COORDINATOR-R22H-READY.md)。默认时钟回归及 controller/admission 均过；镜像已构建，真实部署 dry-run、八份 PVC 保留与单目标预检通过。正常 HTTPS API 仍见两 Home PROVISIONING。等用户终端导入一个镜像后，统筹直接续已授权的服务更新、Home 初始化及 CPU/手动备份验证，无新 worker/W5 轮次或重复范围确认。当前未发布新版本。

**R22G 主链修复已接受，发布前拦截默认时钟崩溃。** [复核结果](reports/COORDINATOR-R22G-REVIEW.md)。W3/W5 的 producer 和租约修复已整合；统筹补测发现正式配置 Now=nil 时新调用会空指针。仅给[原 W3 一个小修](coordination/workers/R22H-W3-default-clock.md)，之后统筹直接复测，无新 W5 轮次。未构建或发布有此缺陷的 Runtime，最近两新 Home 仍 PROVISIONING、PVC Bound；修复后只更新一个 Runtime 镜像，续接已授权的 Home/CPU/手动 NAS 备份阶段，不重复确认或重建盘。四 owner、POD_NAME、旧数据和原路由保留。

**R22F真实试点：两个OIDC成员与SSD盘已创建，初始化尚待Runtime小修。** [现场进展](reports/COORDINATOR-R22F-HOME-LIVE.md)。用户已确认完整范围；r22a/r22b真实登录同UUID/非admin，五处准入与Runtime新owner生效，新1/2Gi RWX盘Bound且选nas-main。之前漏配的POD_NAME已现场及源清单修好。Home仍PROVISIONING：producer资源低于100m/128Mi下限且漏UID/GID标签，原W3修本链与有效租约持续观察→原W5只定向验；之后只更新一Runtime镜像并续当前已授权阶段，无需重新确认。旧6PVC/Home/default/额度与兼容路由保留，未创建CPU试验工作区或运行用户手动备份，不伪造READY。W1/W2/W4暂停，无新worker。

**历史容量说明：** 25000000MB及其旧观测已被本次30000000MB扩容实测替代；以下旧方案和旧截图是历史。

**NAS最新网页配置建议：** 用户已删旧卷，当前卷组可用38147832MB，要求重新推荐。建议公共16M/归档8M/备份8M MB三个NAS逻辑卷，余约16%未分配；尚待应用类型等厂商选项确认，未创建/格式化或切生产目标。[本轮配置表](coordination/NAS-GUI-PLAN-20261125.md)。

**2026-11-25 独立 NAS 已提供地址，正在设计接入：** `192.168.1.201`、VolanStor、仅网页管理；NFS服务和导出已只读确认，未改权限/阵列、未迁移或切换备份目标。[网页配置与接管顺序](coordination/NAS-WEB-ONBOARDING-20261125.md)。个人Home仍按compute Longhorn RWX方案，当前旧用户NFS Home/临时备份仍留control直到接管验证完成。

**2026-11-25 新网络恢复完成：** control `192.168.1.205`、t4-01 `.210`、t4-02 `.211`，三节点 Ready 可调度；57 活动 Pod、Longhorn 26 组件全 Ready，三节点指标正常、备份目标可用，HTTPS 五项200。原数据/用户卷保留，旧 NFS PV 通过单 IP 兼容路由继续使用；[现场修复与用户侧 DNS](reports/NETWORK-RECOVERY-20261125.md)。R21U 业务下一步不变，旧停机状态以下降为历史。

**2026-11-25 硬件升级停机准备：** 当前进度及三节点/Pod/PVC/Longhorn 快照已保存，见 [停机交接](reports/HARDWARE-SHUTDOWN-20261125.md)。R21U 已上线验证，真实用户 Longhorn Home 流程仍待继续；全部 worker 暂停。需先通过 Coder 停止一个旧 CPU 工作区，再由用户在终端运行已准备的关机入口（SSH/sudo 需交互密码）；此记录不代表已经关机。

# Coder 项目状态

**R21U：两个后端更新已通过现场验证。** [实际结果](reports/COORDINATOR-R21U-LIVE.md)。用户恢复验证后，只读确认实际镜像/Ready正确，连续两轮已接受的真实观测推进，旧已释放工作区不再下发/重复报missing，Runtime无报错；原CPU工作区及四PVC保持，两用户旧Home READY/各100GiB，门户/身份HTTPS与NAS备份目标正常。无需重复导入或发布。真实用户Longhorn Home及门户初始化/备份权限流程尚未执行，现有Home未切换；全worker暂停，无新派工或root操作。

**R21S：新版本发布前两处Runtime接线需补齐。** [审查记录](reports/COORDINATOR-R21S-WIRING.md)。基础存储实测已过，现用三个候选服务均Ready；备份生产请求缺createSnapshot，正式kustomize的RBAC缺Home初始化Pod写权限与Longhorn卷读取，另有不必要的provisioner Longhorn授权。现在仅发[原W3小修](coordination/workers/R21S-W3-runtime-wiring.md)，完成后再发[原W5定向验收](coordination/workers/R21S-W5-runtime-only.md)；W1/W2/W4暂停，无新worker。通过后统筹再构建/准备具体发布配置与真实Home联调，不提前切Home/改镜像/Secret或要求sudo，避免重复此前存储全链。

**R21R：容量限制、在线扩容及NAS独立恢复实测通过。** 2026-11-25，用户确认新增范围后统筹实际完成：1GiB写满及另一节点写入均ENOSPC；CSI在线扩为2GiB，两端FS增长并追加16MiB成功；NAS备份Completed/100%，恢复独立2GiB卷实际读回备份时点文件，原卷保留备份后版本。三个测试Pod已删，两2GiB试验卷及快照/备份/class保留，原CPU工作区Ready。[实际结果](reports/COORDINATOR-R21R-CAPACITY-RESTORE.md)。真实Home未切换，下一阶段接已验控制/门户候选并验用户授权、Home申请与工作区；本轮不声称自动备份/门户状态、应用一致性或IDE/GPU通过。无需重派worker或重复本轮测试/审批。

**R21Q：真实跨节点RWX基础测试通过。** 2026-11-25 00:10 SGT，用户确认后统筹实测独立1GiB卷：t4-01/t4-02非root双向写读、删除a后b继续写、重建a仍同PVC/PV且三文件保留均通过。副本仅t4-01 /data/longhorn，share-manager在t4-02。两测试Pod已删，试验PVC/PV保留；旧CPU仍Ready、备份目标可访问。[实际结果](reports/COORDINATOR-R21Q-RWX.md)。平台用户授权、容量写满/扩容、NAS备份恢复及门户Home接线仍未验，现有Home未切换；无需重派worker/主机命令或额外SHA。

**R21P：Longhorn基础部署完成，NAS超时为末尾自检误报。** [现场记录](reports/COORDINATOR-R21P-FOUNDATION.md)、[当前操作说明](../deploy/platform/longhorn/OPERATOR.md)。两compute各14镜像准备完成；Longhorn1.13.0/CSI 26/26 Pod Ready，仅compute的/data/longhorn纳盘；lab-home-longhorn已创建。control NFS活动导出及Longhorn BackupTarget available=true，NAS无需重跑；脚本改本地监听检查，16项通过。旧CPU/Home保持正常。两compute已由用户停用/屏蔽multipathd service/socket；统筹依次刷新manager后两Node的Multipathd均True，26/26组件Ready，备份目标可用、旧CPU正常。基础阶段完成；已准备独立1GiB RWX测试清单及5对象client dry-run，尚未获测试阶段确认/执行；真实RWX、容量隔离、备份恢复和控制服务新版未验，不宣布Home切换完成。下方待终端/未部署是历史记录。

**R21N：首台导入格式故障已修，待终端续接。** [原因与真实工具验证](reports/COORDINATOR-R21N-IMPORT-FIX.md)、[更新后的续接命令](../deploy/platform/longhorn/OPERATOR.md)。t4-01首镜像因下载manifest混入OCI tar被ctr误认Docker而失败；运维脚本已流式过滤多余成员，私有同版本containerd实际14镜像/引用验证通过，系统缓存未动。第一台只更新小脚本，第二台首次复制全包；不重下载/重传首台大归档。仍属已授权基础阶段，尚未Longhorn部署/NAS完成确认。

**R21M基础阶段已确认执行，正在等待主机终端步骤。** [执行记录](reports/COORDINATOR-R21M-EXECUTION.md)、[已授权命令](../deploy/platform/longhorn/OPERATOR.md)。三节点Ready，control NAS只读预检通过；sudo及两compute SSH仍需用户终端密码。尚未导入/建目录/改导出/安装Longhorn；用户返回两份node_prepared/images_verified=14及nas_export_prepared后，统筹继续本次已授权安装，不重复确认。旧Home/数据库/门户不切换。

**R21M：本机接口收口通过，进入真实Longhorn基础阶段准备。** [最终验收与准备](reports/COORDINATOR-R21M-READY.md)、[具体范围及终端步骤](../deploy/platform/longhorn/OPERATOR.md)。W5-R21L通过，最后W2修复已合入并重建；worker功能任务关闭。准备包target/prepare-longhorn-r21m-foundation复用14归档约3.16GB，主机护栏10项/control只读预检/官方chart离线渲染通过。新增节点依赖/镜像/专用目录、control备份导出及Longhorn/CSI/SC需要本次联合确认，尚未实际执行；不转换旧Home，不改账号数据库网关。真实CSI/RWX/隔离/容量/备份恢复和连接/GPU仍待现场。

**R21L：中央候选已整合，剩settings内嵌任务过滤单点。** [整合记录及验证](reports/COORDINATOR-R21L-INTEGRATION.md)。W5-R21K确认W1 selector及公开POST/list通过，settings active/latest漏转换仍未过；只发原W2的[R21L小修](coordination/workers/R21L-W2-settings-only.md)，之后[W5仅复验GET/PUT](coordination/workers/R21L-W5-settings-only.md)，其它worker暂停。已整合已验模块并通过Policy/Runtime构建、测试代码编译、Portal类型和OCI读取，候选未发布/部署；准备目录target/prepare-longhorn-r21l列具体阶段，最终小修后才进入控制镜像/联合安装准备，无root/集群写/额外SHA。

**R21K：本机主要功能通过，现场安装前两项收尾。** [复核](reports/COORDINATOR-R21K-REVIEW.md)、[两人提示词及顺序](coordination/workers/ROUND21K-TWO-SMALL-FIXES.md)。接受W5-R21J主链/接口/重启重领/归档读取；W2移除公开DTO内部租约worker字段，W1把shareManagerNodeSelector改为正确K8s标签key:value，不能用Longhorn tag替代。两人并行、W3/W4暂停、W5仅小复验，不重做主链/镜像。真实Longhorn/CSI仍未部署；收口后统筹准备实际导入及隔离试点窗口。

**R21J：本机存储主链通过，门户接口还有两处小修。** [复核](reports/COORDINATOR-R21J-REVIEW.md)、[下一步提示词/顺序](coordination/workers/ROUND21J-UI-AND-PACK.md)。W5-R21H接受真实Policy+Runtime动态PV初始化与备份回报、自动设置投影、init准入及OCI读取；W2列表500和settings缺target字段仍使门户不可用。W1/W2/W3可并行：镜像归档/前置、两接口、长备份到期恢复；W4暂停、W5小ref后只复验剩余。旧CPU/NFS/节点正常，Longhorn未部署，不重复已过矩阵；代码收口后统筹准备具体安装窗口。

**R21H：旧CPU工作区恢复，修新存储接线并准备试点。** 用户重启NFS后2049恢复，三节点/调度/metrics及旧workspace均Ready；Longhorn仍未部署。[复核及进度口径](reports/COORDINATOR-R21H-REVIEW.md)、[下一轮任务和顺序](coordination/workers/ROUND21H-PILOT-READINESS.md)。W2还有claim SQL/target注入/自动设置desired/动态PV四项，W3补真实init准入/配额；W4已接受暂停。13镜像层实际齐，不重下，但OCI manifest未入blobs、全名缺仓库前缀，W1本地修成品。W1/W2/W3并行，W2小ref→W3组合→W5增量验。到小规模真实试用工程粗估70%，非测试通过率；真实CSI/RWX/隔离/容量/备份恢复/连接与GPU仍待联合。[后续NAS及节点接入设计](coordination/LONGHORN-HOME-DESIGN.md)已补，未实现一键纳管。

**R21G：三节点及调度恢复，R21F组合验收仍未通过。** [复核结果](reports/COORDINATOR-R21G-REVIEW.md)、[原worker提示词及顺序](coordination/workers/ROUND21G-CLOSE-LOOPS.md)。metrics-server恢复；旧workspace因control nfs-server启动绑定地址失败而挂载超时，需用户终端重启现有NFS后复查。W5确认backup claim404、初始化无producer、自动Job未实现；中央另确认Portal active字段错配、快照成功回报缺时间、target字段尚未实装。W1–W4可同步定点修，W2先真实小接口，W3接线，W5随后复验；镜像下载复用现有curl限速OCI工具继续。不合流/部署新后端，真实CSI留联合验收。

**R21F环境恢复：两compute已Ready，仍暂停调度。** 2026-11-24 20:19 SGT只读确认，地址仍10.0.0.213/10.0.0.110；SchedulingDisabled为此前cordon保留，GPU/CSI节点组件已恢复，workspace/metrics-server仍Pending。未自动uncordon或部署Longhorn；[原提示词及并行顺序](coordination/workers/ROUND21F-OFFLINE.md)继续有效，不必重发。以下离线描述为较早快照。

**R21F：计算节点暂离线，继续本机功能闭环。** 2026-11-24控制节点Ready，门户/Coder/Policy元信息/IdP discovery使用现有公开CA验证HTTPS均200；两compute NotReady/SchedulingDisabled，workspace与metrics-server Pending。Longhorn尚未部署。[状态及源码断点](reports/COORDINATOR-R21F-STATUS.md)、[原五人提示词与先后顺序](coordination/workers/ROUND21F-OFFLINE.md)。W1–W4现在可并行，W2先接口小提交、W1先CRD小handoff，W3/W4再完成接线，W5首链后验；修Pending desired-state、Home任务执行/备份闭环和门户旧SSD接口，补真实镜像清单/缓存。无现场写/部署/删除/解除调度；真实跨节点测试待节点恢复。

**R21：Longhorn RWX Home进入并行开发。** 用户确认control `/data`继续作临时NAS，两compute `/data`放虚拟盘；旧数据无需回退、取消额外SHA流程。[共识](../contracts/R21-LONGHORN-HOME.md)、[五人派工与依赖](coordination/workers/ROUND21-LONGHORN.md)。W1–W4现在并行，W1版本配置/W2小契约先交，W3/W4接线，W5首条链路后验收；无新worker。已[清理9个无用旧维护生成目录](reports/R21-CLEANUP.md)，新后端未部署，实际 `/data`/NFS/账号/用户文件未操作。

**R16P：关键代码与本机合成验收通过，转R17实盘试点准备。** [验收记录](reports/COORDINATOR-R16P-REVIEW.md)、[准备包提示词与顺序](coordination/workers/ROUND17-SSD-PILOT-PREP.md)。最新自动调度、实际释放后个人SSD/Home/文件保留、Controller恢复与增长/class目标通过，W5双用户API与消费者/CPU兼容证据已读。现在只给原W1/W3两份同时准备主机执行器和平台组合包，W5等包齐再验，W2/W4暂停，无新worker。不代表真实Coder/内核/NFS已过；现有安装hook仍占位，需先交具体包。无本轮root/现场/部署/产品合流/下载，库及自有PG已清理，只/data计算SSD保系统盘/Home/workspace。下方为历史。

**SSD共享个人空间方向已认可，新增跨用户隔离和逐用户容量硬要求。** [方案与新增验收清单](coordination/SSD-PERSONAL-VOLUMES-PROPOSAL.md)：本人多workspace跨节点共享，管理员按用户设置不同SSD上限，合计受服务端硬限制，Home额度独立；其它用户API/挂载/文件访问和伪造身份均须拒绝。准入固定可信UID、受控CSI挂载、Pod直NFS RPC阻断与后台限额读回是上线门槛，未实测不宣称完成。stop/delete保留数据，NAS定期备份；源A故障会影响远程访问。未部署/接管/data或改现有Home/Scratch API，W5原验收继续，无现场写/下载/root。

**R15R验收：上轮7项修复、模板/表单目标通过，W3/W4代码任务关闭；仅原W1/W2/W5继续。** [本轮记录](reports/COORDINATOR-R15R-REVIEW.md)、[R15S三人同步安排](coordination/workers/ROUND15S.md)。W2原7例及helper目标统筹通过，但刷新拒绝后仍写external、同build实际admit响应仍用新目录两项R15R要求未落实，目标复现均失败；GPU不开放。W3模板4目标/Runtime过，W4类型/7目标过，官方Coder/Jupyter/真实GPU仍待统筹现场。W1基础CUDA层现已约5.16GB齐，未最终构建。用户新下载偏好已落AGENTS/镜像方案：缓存→大陆可访问可信镜像→官方直连→最后代理，当前任务不重来、原5MB/s总限速保留。本轮无新下载、root/现场读写、部署/产品合流或用户workspace操作；CPU已过功能不返工。下方为历史。

**R15Q验收：CPU镜像交接/Jupyter路径修复通过，GPU库存仍需修订，CUDA构建未完。** [五方验收与7个库存/绑定复现](reports/COORDINATOR-R15Q-REVIEW.md)、[R15R原五人同步提示词与依赖](coordination/workers/ROUND15R.md)。W1锁镜像/入口已关闭，CUDA下载实际401退出、无成品；W2源时间已过，但新泵漏外部占用、旧/离线容量仍放行、RESERVED去重不正确，0013旧CPU NULL/原GPU重放失败，暂不合CPU。W3 Jupyter两模式目标与可信GPU约束单元过，真实官方代理浏览器待统筹，模板GPU消费者只等W2 helper小提交；W4原2表单和类型过，混卡可选失败需小修/补型号显存展示；W5已有结果按实际范围接受，继续增量QA。无本轮root、现场读写、下载、部署或产品合流，不操作用户验收workspace；GPU仍未批准开放，CPU已过项目不返工。下方为历史。

**R15P各方报告已复核，整体暂不通过；R15Q复用原五人同步推进。** [验收结果](reports/COORDINATOR-R15P-REVIEW.md)、[发送顺序与五份提示词](coordination/workers/ROUND15Q.md)。W1已交CPU导入脚本，但成对旧镜像替换漏检、启动说明与模板矛盾，CUDA仍只有方案；W2原多卡/缩容两bug及W5十项通过，中央真实HTTP另复现观测时间丢失、旧快照覆盖，库存实源刷新/约束冻结未完成；W3 Jupyter直连HTTP/kernel通过，但健康检查404且官方代理/owner授权未验；W4本轮没有新任务故无R15P报告，现在可接已到的型号申请字段；W5补实际消费者漏检。W3优先独立Jupyter小修，不等CUDA/GPU；W2先交HTTP/样例小提交；W5分项复测。未合带缺陷产品、镜像层下载、root或现场写，既有CPU连接/Home不返工，保留用户验收工作区；本轮未重新查询其运行状态。下方为历史。

**R15P驱动输入已补齐（2026-11-19）：** 用户提供两节点实际nvidia-smi输出，均为580.178.04、各2张T4、每卡15360 MiB（15 GiB）。[交接facts](coordination/evidence/R15N/gpu-image-facts.json)和[W1提示词](coordination/workers/R15P-W1-images.md)已更新，W1可继续CUDA兼容选型与候选构建，不等GPU后端；总5MB/s下载约束不变。仅更新交接，没有下载、驱动升级、集群写或开放GPU。

**R15N真实连接通过：CPU新建已恢复，保留一个可直接验收的成员工作区。** [现场报告](reports/COORDINATOR-R15N-LIVE.md)、[R15P四人并行与依赖](coordination/workers/ROUND15P.md)。普通成员 `cpu-agent-r15n`（3aaf7f16…249f）Agent connected/ready；官方SSH、实际浏览器终端命令及Home回读、VSCode工作台均通过。原模板活动版本e40be3c5…647d；两owner namespace新增独立精确网关443策略，原隔离保持，主Runtime镜像仍bb8c54c…，无本轮root/镜像导入/网关改动。保留占用2CPU/4GiB/1workspace，reserved0，CPU开放、GPU关闭；Home/预算/角色及14PV14PVC保持，持有的成员会话已logout401并删token。W2三项GPU约束与W5原目标过，但新增一单2卡刷新少扣、容量缩到0后释放受CHECK阻断两例失败；真实库存泵及Runtime约束消费者仍缺，不合GPU到CPU。下一轮W1镜像交接/CUDA候选、W2库存与契约、W3先CPU Jupyter再GPU消费、W5按ref增量QA同步，不新增worker；CUDA版本等实际驱动，Jupyter/新工具镜像未宣称上线。下方为历史。

**R15M现场已完成：CPU真实创建/停止/重建/删除、Home持久化与额度拒绝通过；Agent网络仍待修。** [本轮现场与验收](reports/COORDINATOR-R15M-LIVE.md)、[R15N原W2/W3/W5同步派工/先后依赖](coordination/workers/ROUND15N.md)。已合W3 e9c346e及W5安全QA，产品9272516；用户导入2镜像后Policy7c9bffc…/Runtimebb8c54c…上线、schema7→9。两旧无Pod预留正常释放；普通成员Pod在lab-t4-02 Running/Ready、USED2CPU4Gi1ws，停止后占用归零，重建及删除后另建均回读同一NFS Home文件。32CPU超过24CPU预算被Policy拒、无reservation，成员管理员接口403/管理员200。Agent下载因候选域名无法解析而重试，官方SSH超时，终端/IDE不能声称通过。三试验workspace均删、两NS无工作负载/Service、used/reserved零、CPU新建暂停等网络修订，GPU仍关。全部预算/Home/角色与14PV14PVC保留；一次性bootstrap env已退役并正常登录恢复显示名，网关/CA/NFS未改；三存储unit active，会话已清理。W2最后一卡并发200/409已过，另发现事务内漏验整卡/tier/混卡三项，GPU不合CPU。新r15k工具镜像仍未导入计算节点。下方为历史。

**R15L复核完成：CPU本机候选通过，新工具镜像CLI通过但缺模板env，GPU继续关闭。** [统筹复核](reports/COORDINATOR-R15L-REVIEW.md)、[原W2/W3/W5同步派工及依赖](coordination/workers/ROUND15M.md)。已读取W5原始实际组件联合5/5、官方协议4/4和新r15k双UID只读根日志，统筹抽查容忍项及观察/换代保护通过。W5的两份待审批申请201不能证明GPU超卖，其失败判据需纠正；每类型原子库存/可信型号调度未完成的源码事实仍阻止GPU启用。W3先补可信LAB_WORKSPACE_ID及CronJob归属，W2库存与契约并行，W5按指定ref做增量QA；不新增worker，不让GPU阻塞CPU更新准备。共同标签当前存在，543efb8与d39658a产品一致。无本轮现场写/导入/下载/网关改动，CPU真实生命周期仍待上线后验证。下方为历史。

**R15L：最新W1/W2/W3报告已读取，独立验收W5提示词准备好。** [职责与启动顺序](coordination/QA-ROLE-R15L.md)、[可直接转发给W5](coordination/workers/R15L-W5-independent-qa.md)。W1新wrapper镜像与W3三项修复已合共同CPU QA，待独立复验；W2 GPU新增型号字段但每类型库存原子扣减/释放未完成，独立留分支评审。建议用户新增一个W5承担本机跨服务测试和复现，统筹继续终审、合流与现场执行，网页/sudo联合边界保持；未自动创建worker。本轮只准备QA交接，无现场更新，CPU暂停和4CPU/8GiB/2workspace待释放预留、Home/预算/数据保持。下方为历史。

**R15K：退账后端和新镜像运行复验通过，CPU现场已创建Deployment/RS，Pod仍被默认容忍项误拒。** [验收/现场](reports/COORDINATOR-R15K.md)、[派工顺序](coordination/workers/ROUND15K.md)。W2官方协议回归全过；真实组件联合3过2失败，原W3需修生产者标签识别、释放后换代标志与Kubernetes原生NoExecute容忍项三处。W1镜像双UID/真正只读根/无网工具smoke通过，仅余构建入口和Codex状态隔离；W2直接继续GPU类型链。原W1/W2/W3可同步接任务，W3不等其它，W4现有交付先由统筹验收。新控制服务尚未部署；现有模板活动版本已更新f9f1d78d…4205，试验已取消/停止/删除、无残留Pod/工作负载/Service，CPU暂停；4CPU/8GiB/2workspace未使用预留待正常回收。14PV14PVC、两Home/100GiB及预算/数据保留，无本轮sudo/导入/NFS/网关变更。下方为历史。

**R15J：已读W2/W3最新报告并复测，剩余工作和发送顺序已明确。** [复查](reports/COORDINATOR-R15J-REVIEW.md)、[派工/依赖](coordination/workers/ROUND15J.md)。W2原7目标/W3原3目标通过，但中央按真实Coder响应补测有3处失败：已删410无法回收、成功终止状态字段混用、缺完整查询列表仍允许；W3尚未调用新释放接口。现在W1/W2/W3可同步继续，W3最终接线等W2小契约修订，W4已交管理页先由统筹验收、型号表单等后续GPU字段。先跑通CPU退账与生命周期，镜像制作独立并行。新代码仅本机QA，未部署；现场CPU暂停/旧预留及Home/预算/数据保持，无新增root/导入或生产库写。下方为历史。

**R15H：CPU模板真实导入通过，首次创建发现两条调度排除条件被误拒。** [结果](reports/COORDINATOR-R15H.md)、[原W3模板小修](coordination/workers/R15H-W3-cpu-affinity.md)。13项目标测试和候选官方导入/模板发布/成员不能修改均过；真实创建已完成身份、授权、预留和binding，但尚无Pod。对同一授权，保留compute/两计算节点名单、去两条冗余DoesNotExist的服务器预检通过，优先只修模板，不重导Runtime。失败试验已正常停止/删除、临时Service清理，CPU新建暂停；超过原expires_at后仍有2CPU/4GiB/1workspace预留：无Pod实例缺少可信退账路径，已纠正自动TTL判断。原W2先补小契约/后端，W3再接观察，不能伪造UID或SQL清零。两Home/100GiB与预算、14PV14PVC保持，真实文件/终端/运行中停止仍待验证。原W2/W3本次提示词可同步发送，W3调度先做、无Pod释放接线等W2契约；W1/W4已有任务继续，不新增worker。

**R15G现场：Runtime已更新、限定准入已接通；CPU模板真实导入失败，仅原W3小修。** [现场结果](reports/COORDINATOR-R15G-LIVE.md)、[W3提示词](coordination/workers/R15G-W3-real-import.md)。用户导入true后新版控制服务rollout/两NamespaceReady通过；原两owner五准入对象已生效，真实provisioner API dry-run经Policy拒绝无binding，TLS/服务链正常。官方Coder模拟start导入会调用helper却没有真实workspace/build编号，当前模板的“空transition才是preview”假设错误；八项mock未覆盖。未创建模板/用户Pod、未开CPU池，不绕过gate。两Home/各100GiB、预算/账本、14PV/14PVC UID/spec/Bound及其他控制器均保留，三个存储unit active。原W3可与W1/W2/W4已有R15G同时继续，此任务不等GPU/新镜像，不新增worker。以下为历史。

**R15F：CPU修订通过，单控制服务镜像已备妥；目录、型号授权和管理页继续。** [验收报告](reports/COORDINATOR-R15F.md)、[发送顺序与提示词](coordination/workers/ROUND15-CONTINUE.md)。Runtime目标回归和全部Go包、离线模板8项、前端类型/目标5项及Policy串行4项通过；并发同key请求仍产生8张单，需W2定点修复。W1尚无完整新镜像，具体GPU型号权限链和W4管理页尚未完成，均未上线。原W1/W2/W4现在可同步继续，W4型号表单等W2可执行契约，原W3当前CPU任务关闭；CPU使用已有镜像，不等新环境功能。单Runtime更新包 `target/prepare-runtime-r15f` 已通过只读预检与真实image patch server dry-run，等待用户终端sudo导入；当前未有导入记录、尚未激活，线上旧Runtime仍1/1。两Home READY/各100GiB、预算和原数据保留，不重做存储/账号/网关或整包SHA。以下为历史。

**R15验收未整体通过，原四worker按R15F继续，当前线上保持R14L。** [结果](reports/COORDINATOR-R15.md)、[修订提示词](coordination/workers/ROUND15-FIXES.md)。静态CEL真实API5项和原Terraform gate5项通过，但Go Webhook仍误拒已调度Pod正常更新，自身catalog示例也校验失败；新后端重复建单/虚假模板可发布、新页面丢说明/必填不一致/假未接入均有中央功能回归。具体GPU型号申请授权链未实现；镜像配方与真实缓存底座不一致、尚未构建。只合流QA，不部署新模块，Home两用户READY/100GiB和原预算/数据保持；临时4个限定策略均已清理，合成测试库已DROP，无root/新镜像下载。不新增worker，W3小修先交、W2契约先给W4，保持总5MB/s下载约束。

**R15补充：支持具体GPU型号的完整链路已加入原提示词，尚未实现。** [要求](coordination/GPU-TYPES-R15.md)。用户尚未转发，本轮原四提示词已同步更新；选择型号/显存/整卡数量必须进入申请审批与真实调度，等级仅标签。现场只登记4张T4；当前型号授权约束未贯通，不能把模板有selector当异构GPU分配已完成。W3仍先交CPU CEL小修，同节点混卡精确分配先标不支持，不新增worker/现场写。

**R15开始：CPU准入现场发现CEL默认字段误拒，已撤回新增准入；环境镜像设计与四份提示词已准备。** [现场/分工](reports/COORDINATOR-R15-PREP.md)、[方案](coordination/IMAGE-ENVIRONMENTS-R15.md)、[提示词](coordination/workers/ROUND15.md)。两Home READY和既有服务保持；两节点缓存可复用，实际TLS及7对象server dry-run通过，但普通Pod CEL `hostNetwork`缺字段报错，未声称CPU成功。原W3先R15A修小项，其余原W1/W2/W4并行镜像/环境申请后端/中文页面，不新worker或自动部署。Mac7890代理新增下载总限5MB/s，先缓存，单一队列；不重做Home/身份/SHA。新镜像/目录/申请尚未上线。

**R14L已上线验收：两用户Home均READY，各100GiB，网页14项通过。** [结果](reports/COORDINATOR-R14L.md)。用户终端完成执行器更新；管理员内核限额独立读回107374182400 bytes，成员真实页面点击配置后自动刷新就绪。独立UID/project、两对Bound Retain卷及两份NFS导出真实存在，原12PV/12PVC/账号/预算保留；六服务1/1、三存储unit active。普通成员访问管理接口403。只读服务凭据已续期至2026-11-25 14:54:30 SGT，仍为精确三RO scopes，原OIDC-only保持。所有worker关闭，无需新派；下一步CPU模板/有限准入及真实工作区生命周期，尚未声称客户端挂载/EDQUOT/扩缩容/IDE通过。以下为历史。

**R14K主机续接：资源空间、盘级配额与后台服务已接通；Home目录修正后重试。** [现场记录](reports/COORDINATOR-R14K.md)。helper真实路径已实际通过，内核配额accounting/enforcement均开启，三个存储服务active；原Home首次尝试因目录被umask建成0700而失败。已修安装模式并准备专用resume，经正常管理员接口重试并读取per-project限额，不重做镜像/部署或改SQL。等待用户终端执行，Home尚未READY，全部worker本轮已关闭，数据/身份/预算保留。以下为历史。

**R14K：两名测试用户资源空间已真正就绪；Home接入待主机预检重试。** [验收与现场结果](reports/COORDINATOR-R14K.md)。全部worker修订通过，存储两组55项、真实API全链27次dry-run通过；Runtime及最小存储权限已接通。主机安装停在helper快捷路径与严格保护不兼容，统筹已修为固定版本路径并请用户同命令重试；存储服务尚未启动，Home未READY。原数据/身份/预算/任务保持，未发布模板或创建工作区。以下为历史。

**R14J：UID恢复与Runtime选主修订通过，修正版Runtime镜像已准备。** [验收](reports/COORDINATOR-R14J.md)、[接入步骤](coordination/PREPARE-HOME-R14H.md)。52项存储及Runtime目标检查通过；等用户终端导入单镜像后恢复真实资源空间。两用户NFS接入补测发现导出覆盖、续行解析和失败缓存三处缺口，只原W1定点修复；Home安装阶段已阻断，不启用已知有错版本。当前没有本轮root/集群写，线上Policy/Portal保持，Runtime仍暂停0，Home未READY；旧数据/预算/任务不变。以下为历史。

**R14现场：权限服务和新门户已上线，真实网页7项通过；Home仍未就绪。** [现场结果](reports/COORDINATOR-R14H.md)、[实际回退](coordination/executed/R14F/README.md)。真实候选库已备份并升级1—7，目标/任务/身份及12PV12PVC保持；页面已分开设定与实际上限。Runtime首启被真实Lease微秒格式校验挡住，已暂停0，未创建两用户Namespace；原W3定点修，W1只补真实UID下的中断恢复。W2/W4关闭，不新worker、不重做旧矩阵/整包SHA。未写个人文件/NFS/准入/模板/工作区或网关。以下为历史。

**R14F：W2/W3通过，W1只余卷删除前保护；控制服务部署包已准备。** [验收](reports/COORDINATOR-R14F.md)、[实际操作范围](coordination/PREPARE-CONTROL-R14F.md)。原48项/恢复回归、独立库3项及Runtime真实wire通过；W2/W3关闭、W4不返工。新增3个错卷输入仍未被拒绝，原W1定点修复。新Policy/Runtime OCI、13个Runtime基础对象及Portal更新已完成只读预检，等待用户终端导入两镜像后统筹继续备份及部署；不含存储执行器/准入/模板/工作区/网关。此记录时线上仍R13F，Home未READY，预算/旧任务/文件保持。以下为历史。

**R14跨服务验收未全过，原W1/W2/W3按R14F补修，W4代码通过暂停。** [真实结果](reports/COORDINATOR-R14.md)。模块/前端构建过，但新功能复测确认resize重放/中断恢复/外来卷归属、旧pending目标误作actual、Runtime传输丢Home容量导致PVC=0仍失败；完整渲染还忽略镜像输入/缺具体接线。已有功能保留，只修所列缺口，不新worker/整包SHA。没有本轮root或真实候选库/集群部署，独立评审库已清理；线上仍R13F，Home未就绪。以下为历史。

**R14新功能：Home容量实际同步与真实工作区/权限试点准备，原四位并行。** [共同契约](../contracts/R14-HOME-QUOTA.md)、[分工](coordination/workers/ROUND14.md)、[联合计划](coordination/JOINT-HOME-R14.md)。W3 R13H发布两模式协议已过，500子串假绿等小修并入本轮；不再单独循环旧验收。实现目标与实际配额分离、停工作区后扩缩容、失败/重试、Runtime NamespaceReady与存储容量投影、页面真实状态。刚只读核对Runtime/存储unit/两Namespace仍未部署，Home尚未READY。所有现有预算/身份/数据保留，100Gi不是代码常量，当前没有R14集群或真实库写。线上R13F门户不变。以下为历史。

**R13G：W1安装包验收通过，仅W3继续发布收尾。** [验收](reports/COORDINATOR-R13G.md)。真实安装器生成产物、包外入口及units/配置5项过；W3 profile/Home/CA参数、CPU校验、真实私有CA握手过。仍有ACL方法/字段错误、未知500和未读权限假绿；现网实际没有template_rbac许可，原W3按R13H准备显式免费Policy gate方案，不能宣称精细ACL已生效。W1/W2/W4暂停，不新worker/整包SHA。线上R13F门户不变，本轮无root/集群/真实模板写，Home仍未就绪，全部数据/预算保持。以下为历史。

**R13F：门户刷新修复已上线，W1/W3继续定点补修。** [验收结果](reports/COORDINATOR-R13F.md)、[实际接入与回退](coordination/executed/R13F/README.md)。真实App目标8项、正式构建、上线HTTPS浏览器9项通过：表单草稿保留、Home自动查询且如实处理中、预算保持、四卡采集与退出正常；五应用1/1、采集2/2。W4关闭，W2暂停。W1包内入口/软链与W3发布参数/成员限制/CPU校验/CA仍有实测失败，原两位按R13G补，不新worker、不重做旧矩阵/SHA。Home尚未实际创建，没有root/新存储/模板/Runtime/工作区部署。以下为历史。

**R13验收未全通过，本轮代码仅合流QA，尚未上线。** [验收与复现](reports/COORDINATOR-R13.md)。Storage40项、前端相关15项过，但真实App刷新会卸载表单；CPU profile默认GPU1、PVC配额0会挡Home、公共卷尚未关闭、导入入口只有计划、运行顺序待修。存储runner本体存在，实际安装/内部连接方案仍需补齐。原W1/W3/W4仅按R13F定点收尾，W2不动、不新worker。线上R12W4与实卡采集继续，Home/准入/模板/CPU工作区未实际启用；保留用户额度/旧数据，不为验收改假READY或重做整包SHA。以下为历史。

**R12W4：三项界面修订已上线并通过实际网页验收，W4关闭。** [结果](reports/COORDINATOR-R12W4.md)与[实际接入/回退](coordination/executed/R12W4/README.md)。桌面/手机有返回门户链接、AI聊天入口隐藏且直达路径回工作区、无GPU节点无逐卡按钮；实际HTTPS浏览器10项通过。当前gateway为nav-r12w4-fe22521，仅增加静态资源路由，原登录/API/WebSocket沿用；Portal1/1、真实四卡采集仍2/2。四worker暂停，不新增任务/整包SHA/旧矩阵；用户强制刷新一次即可查看。Home/准入/工作区/PTY-IDE实连仍待后续阶段。以下为历史。

2026-11-17：按用户要求简化两个候选测试账号的登录密码，私有登录记录已同步；新密码真实浏览器登录/退出4项通过，原UUID及普通成员/实验室管理员角色保持。凭据不写入Git，操作与验证记录位于 `target/password-change-20261117/`。

**R12按用户反馈快速修功能，原W1/W2/W4恢复工作。** [问题与分工](coordination/PORTAL-REVIEW-R12.md)：确认Mac根CA信任未生效、生产退出配置版本与可信issuer缺失、GPU未知误标数据过期；用户要求隐藏AI聊天入口、按型号汇总GPU、去CPU/RAM总和、NAS不作为K8s节点、使用用量条。当前问题已定位、提示词已交付，尚未修复上线。停止例行整包SHA与重复封装，保留目标功能测试和真实浏览器验收；不新增worker，W3暂停。A1服务器/数据保留仍有效，但不能声称完整网页退出已通过。

**A1服务器部署完成并通过，等待Mac网页联合验收。** [执行报告](reports/COORDINATOR-A1.md)、[实际配置/回滚](coordination/executed/A1/README.md)：40对象/五服务已就绪，当前Pod零重启；官方Coder仅OIDC、两五位密码测试身份与管理员分离、全零额度/未配置Home。真实HTTPS协议19/19、最终服务器17/17；12PV12PVC身份/spec/Bound保持、旧11控制器仍停，三库追加持久备份完成。现场仅修正Coder启动command和候选IdP内部来源，原制品不重做。用户用macOS，待配置公开CA信任/两个候选域名解析后继续实际浏览器；不把协议验证写成网页验收。四worker仍暂停，Home/准入/工作区/GPU/IDE未执行。下方为历史。

**A1应用与入口阶段已获用户明确批准，正在执行前置步骤。** [本阶段执行记录](reports/COORDINATOR-A1.md)。预检9/9、部署包31文件校验、写前卷/控制器/节点baseline完成；服务器sudo需要交互密码，已请用户在服务器终端运行固定包主机入口。主机完成后直接继续本次已批准的服务/账号/正式候选入口部署，无需重复权限确认。当前尚无A1集群写，A0与旧平台状态保留，四worker暂停。

**A1候选应用与入口准备完成，等待本阶段执行确认。** [准备验收](reports/COORDINATOR-A1-PREP.md)与[具体范围/步骤/回滚](coordination/JOINT-A1.md)。用户已完成只读网关检查并选定独立候选CA，本地签发/域名匹配已过；真实Caddy本机检查36/36、现场只读9/9。包含40个预期新对象（2个动态Secret待真实UUID/RO token），固定镜像/站点网络/只读操作入口；尚无A1镜像导入、Pod/账号/迁移或网关/hosts写。旧入口/数据和A0保持原状。四worker暂停，本轮不改产品；Home、准入、CPU/GPU与连接服务后续单独验收。下方为历史。

**A0首次真实集群基础阶段完成并验收通过。** [本轮报告](reports/COORDINATOR-A0.md)，定位 `coordination-a0-foundation-accepted-v1`。11资源已创建、3PV/3PVC Bound、PG18.6 Running/Ready且0重启；三个独立库与非超级角色初始化，初始备份已在持久卷生成并完成目录/SHA校验。旧9PV+9PVC身份/spec/Bound与旧11控制器0逐项保留，3节点Ready。实际配置已[回填](coordination/executed/A0/README.md)，不要重跑创建/初始化或覆盖绑定。当前仅数据库基础上线，Coder/IdP/门户/准入/Home/工作区/GPU与正式入口尚未部署/验收，四worker暂停。下方为历史。

**A0基础阶段已获用户确认，正在执行前置步骤。** [执行记录](reports/COORDINATOR-A0.md)：用户明确批准新候选目录/11资源/三库及角色/备份，不用再问同一范围。普通用户预检与写前baseline已完成；服务器sudo仍需交互密码，已请用户按包内单一入口准备目录。当前root-prepared.json尚未产生、尚未创建集群对象；旧11控制器0、9PV+9PVC保留。目录准备完成后直接继续已授权A0，四worker暂停。

**R11F身份镜像验收通过，首次集群基础阶段准备就绪。** [独立报告](reports/COORDINATOR-R11F.md)，定位 `coordination-round11-identity-accepted-v1`。已合W2修订，新的私有PG18fixture中两次只读UID1000启动健康200/200、metrics404与realm跨容器持久化均过，中央8/8。身份supplement21文件校验通过，四R10镜像不返工；四worker暂停。已备好[A0具体范围](coordination/JOINT-A0-R11F.md)：仅11个新资源、独立三库与运行包卷，私有输入/默认只检查脚本和SQL临时实测已齐，等待用户确认首次集群写。尚未root/真实Secret或DB/集群/正式入口/Home写，旧数据保留。下方为历史。

**R11部署前预检：实际Portal只读启动通过，身份镜像待一项修订。** [本轮报告](reports/COORDINATOR-R11.md)，定位 `coordination-round11-predeploy-review-v1`。R10四镜像保持有效；官方Keycloak26.8.2按现有生产配置在只读根下自动构建失败，交[原W2补优化镜像](coordination/workers/R11-W2-keycloak-readonly.md)，需真实合成PG健康正例，不新worker。已准备[基础10对象/新卷路径/候选CSR预案](coordination/PREDEPLOY-R11.md)，未apply或签发；正式私有输入、DNS/TLS/网关仍待联合窗口。3节点Ready、旧11控制器0、9PV+9PVC保留；本轮无root/现场写，W1/W3/W4暂停。下方为历史。

**R10联合构建完成并验收通过。** [本轮报告](reports/COORDINATOR-R10.md)，定位 `coordination-round10-build-accepted-v1`。工具已安装，配额helper静态编译，四镜像普通用户构建/导出12步exit0；实际OCI内容4/4通过。交付 `/home/jay1an/coder/target-r10/build-20261116T155227Z`，58文件完整校验；含真实镜像manifest摘要与来源，原R9E包不变、产品61ebbe4。最终镜像启动/只读根与真实集群、Home硬配额/PTY/IDE仍未验收；尚未导入/部署/修改真实数据或网关。四worker暂停，下一现场窗口先准备真实输入与保数据回滚。

**R9E离线发布封装验收通过。** [独立报告](reports/COORDINATOR-R9E.md)，定位 `coordination-round9-release-accepted-v1`，产品仍冻结61ebbe4。接受包为 `/home/jay1an/coder/target-r9e/release-20261116T141825`：12项发布验证、9项真实重建/网页资源验证、新包再次12项均无失败。原W1本轮关闭，四worker暂停，不新派修复。下一步为[范围明确的联合构建窗口](coordination/JOINT-BUILD-R10.md)，须用户确认后才安装工具/编译helper/构建本地镜像归档；尚未部署真实集群。只读刷新3节点Ready、4 GPU allocatable、旧11控制器0、9PV+9PVC保留。原包/数据/备份保留，过期预览不恢复。下方为历史。

**R9F：成品基础检查12/12通过，实际发布执行仍待三类修订。** [本轮报告](reports/COORDINATOR-R9F.md)，review定位`coordination-round9-execution-review-v1`，产品冻结61ebbe4。151hash/存储自包含/context与公开挂载等已过；但实际打包器输出丢完整manifest、README校验命令有语法错误、发货Nginx配置与冻结来源不同并把JS/JSON/health返回成首页。只由[原W1修发布执行](coordination/workers/R9E-W1-executable-release.md)，不重开R8/W2/W3/W4。真实镜像/集群仍未部署；无root/现场写，原4320已到期关闭，旧包/数据/备份保留。下方为历史。

**R9发布包验收：8项通过、4项封装待补，R8代码冻结保持。** [本轮报告](reports/COORDINATOR-R9.md)，协调定位`coordination-round9-pack-review-v1`，产品仍61ebbe4。实际包90文件校验/4个amd64服务/runtime-pack/三provider真正离线安装/正式Portal及退出JSON通过；但存储工具--help缺共享源码、服务镜像上下文、公开配置挂载、真实packager/联合手册缺失。只给[原W1补发布封装](coordination/workers/R9F-W1-complete-package.md)，不重做已过业务、W2/W3/W4不派工。原4320已于2026-11-16 21:26:39 SGT按原TTL结束，handoff撤回、四端口关闭；不再发旧入口。未root/集群写/真实库NFS/导入或网关变更，旧数据/备份保留。下方为历史。

**R8B最新：本轮代码修订验收通过，进入R9发布包准备。** 产品`9d26f66`，报告点`1d8dbd3`，冻结`coordination-round8-code-accepted-v1`，见[独立验收记录](reports/COORDINATOR-R8B.md)。执行11/11、最终清单4过0失败1待现场、full失败旧文件/旧PLAN清理、三文件hash和回滚通过，三项收尾关闭。原W2/W3/W4暂不派工，只由[原W1准备最终制品与联合执行材料](coordination/workers/R9-W1-release-pack.md)，不新worker、不重复旧修复。尚未部署真实集群；镜像/私有输入/DNS/TLS/NFS与真实连通、CPU/单卡GPU仍待下一阶段联合验收。本轮无root/现场写，4320仍200且依原TTL到21:26:39 SGT，旧数据/备份保留。下方为历史。

**R8X最新验收：11/18/21项全部通过，最终部署仅原W3三项待修。** 产品`2a42ba9`，定位`coordination-round8-bundle-review-v1`，见[本轮报告](reports/COORDINATOR-R8X.md)。W2发布完整协议/来源/管理跳转与409、W3官方OIDC解析/证书链和密钥验证/既有路由均通过；W1/W2指定主流程/W4暂停派工。最终合流完整合成输入正例过，但Secret已有对象证据key校验、bad source残留旧部署包、Policy8099网关放行三项仍失败；按[原W3定点提示词](coordination/workers/R8B-W3-bundle-closure.md)修，不新worker，不重做已过全套。静态HTTPS显式规则缺失仅作联合网络验证项，不当现场丢包证明。未执行root/集群写/真实库/NFS/镜像导入/网关变更；4320按原TTL保留至21:26:39 SGT，旧数据/备份保留。下方为历史。

**R8P最新：W1本轮修复通过，W4保持关闭，仅W2/W3继续。** 产品合成点`4364af1`，定位`coordination-round8-execution-review-v1`，见[本轮验收](reports/COORDINATOR-R8P.md)。原21/11、W1四项、阶段降级清理、真模板打包、路由和回滚通过；跨产物18项16过2失败，新执行/官方配置/TLS11项2过9失败。真正发布--apply会TypeError，最终官方解析仍OIDC signup=true及错误scope格式，TLS错配与凭据/Namespace引用仍需拒绝。只按[执行路径收尾](coordination/workers/ROUND8-EXECUTION-FIXES.md)给原W2/W3，W1/W4不重派、不新worker。统筹没有代修产品、root/集群写/真实账号库/网关操作；4320仍按原TTL到21:26:39 SGT，旧数据/备份保留。下方为历史。

**R8J最新验收：W4关闭，实际部署包仍未通过。** 产品合成点`c4ae6f5`，定位`coordination-round8-pack-review-v1`，见[本轮报告](reports/COORDINATOR-R8J.md)。旧21/11/5项、退出组件6项/类型检查和新前端真实浏览器12项通过，含异常→无法确认→重试识别真实登录；本轮前端不再返工。新跨产物17项3过14失败，确认PG地址/实际输出、残留激活SQL、空模板发布、未接初始化、最终bundle镜像与配置/CA/同源路由等仍有实物缺口。按[部署产物修订](coordination/workers/ROUND8-PACK-FIXES.md)：原W1/W2先做，W3消费其本次提交再合流，W4暂不启动，不新worker。统筹只改QA/协调文档；无root/集群写/真实账号库/网关变更。旧服务继续退役保数据；现有4320仍正常身份版，到2026-11-16 21:26:39 SGT，未原地升级本次新前端。下方为历史。

**旧平台退役已完成（2026-11-16，用户明确确认范围）**：旧Coder、旧门户/Keycloak/操作器、旧遥测及数据库等11控制器为0，历史本机演示停止，旧定时备份暂停；18个PV/PVC、个人文件、源码和19个本机库保留，当前4302候选健康不变。旧库已备份并实际恢复核验；校验目录超出旧Coder Pod临时卷限额造成其重建，今后恢复旧版须使用备份，详见[完整退役记录](reports/COORDINATOR-LEGACY-RETIREMENT.md)。新候选未部署、R8准备继续，worker不自动重启旧服务。下文“现网运行/4190保留”均为此前历史。

**R8F正常身份退出已通过，整体部署准备仍未通过。** [最新报告](reports/COORDINATOR-R8F.md)，产品点e637196、定位`coordination-round8-joint-review-v1`。21输入/登记/准入、5配置、25前端及类型过；统筹直接合流W2新4320与W4前端，成员/管理员完整退出/刷新/再输密码和隔离10/10通过。新候选到2026-11-16 21:26:39 SGT，原4302已过期。[当前网页与连接方法](coordination/PORTAL-REVIEW-R8F.md)。仍有W1生成器/实际数据库文件、W2初始零额度/发布阶段、W3有效准入覆盖/全平台路由清单和W4旧marker遇503误报，按[原四worker联合收尾](coordination/workers/ROUND8-JOINT.md)定点补，不重做已过身份任务、不新worker。本轮无集群写/root，旧平台保持退役保数据，新试点尚未部署。

**R7本机中文身份候选验收通过，进入用户页面联合验收**，见[最新记录](reports/COORDINATOR-R7.md)和[页面入口/反馈](coordination/PORTAL-REVIEW-R7.md)。W2原9/9、统筹独立12/12和真实浏览器整链复跑均过：中文五位OIDC、同UUID、成员/管理员权限、刷新隔离及CSRF申请/取消成立。当前4302候选到2026-11-16 18:18:31 SGT自动退役。W2/W4本轮完成，暂不新派工；页面意见汇总后给原W4，其他已过项目不返工。不新增worker/分支，资源/存储/原生连接及正式TLS未接，现网/已有Keycloak/4190及现场边界保持。以下为历史。

**最新：第五轮本机集成验收通过**，产品合成点 `287a685`，完整定位 `coordination-round5-integrated-v1`，详见 [R5J统筹报告](reports/COORDINATOR-R5J.md)。原24项、3个数字边界、Go/独立PG/vet、前端44项通过；实际LiveApi原9项与新增8项都在同一源码版本通过（新8项另跑部分故障一轮）。健康资源200、CPU=124m、非法cursor400、跨用户404、停止后无ready均符合预期。当前可[联合验收中文网页](coordination/PORTAL-PREVIEW.md)，统一4190；实际Lab服务/隔离库，上游Kube/资源/账号/工作区为评审数据，真实终端/IDE与集群/NAS仍待现场。原worker不重发旧任务，界面意见集中[记录](coordination/PORTAL-REVIEW-R5.md)后给W4。root、集群写、现网部署未执行。下方保留各阶段历史。

最新修订复验：四方 R5F 已合成，产品点 `f68492e`；原 **24 个统筹场景全部通过**，Go/独立 PG test/vet、Portal 42 项与构建通过。但实际 Lab Resources→Policy→LiveApi 健康资源仍503，纳核CPU非整毫核、cursor错误映射与数字null/缺失仍需修，详见 [R5F 统筹报告](reports/COORDINATOR-R5F.md)。工作区/连接读取、跨用户404、停止后ready=0的本机真实组件链路已通过，上游Kube/Coder仍模拟。当前[共同链路任务](coordination/workers/ROUND5-JOINT.md)从 `coordination-round5-joint-review-v1` 补 W1/W2，W4验收共同版并把“Agent 已连接”改为“连接服务在线”；W3暂不返工。4185仍为演示，真实终端/IDE、集群与root操作未验收/执行。以下保留此前验收记录。

第五轮 W1–W4 已交付并合到 `integration/review-round5`，产品合成点 `1fd6b8a`；**统筹验收未通过**，见 [R5 报告](reports/COORDINATOR-R5.md)。模块 Go/真实测试 PG、前端 35 项测试与构建通过，但新增 24 个验收场景均未满足，涉及资源统计/过期数据、生产接线/DTO、原生连接凭据与状态、页面缓存/分页/重试。继续原四个 worker，使用[修订提示词](coordination/workers/ROUND5-FIXES.md)，基线 `coordination-round5-review-v1`，统筹只指导和验收。4185 是可看布局的中文**演示**，不是真实资源或连接成功证据；原 4182 本次探测未响应。未执行 root、宿主机、集群或现网数据库写入。

第四轮 W1–W4 已交付并合到 `integration/review-round4`，统筹接线/加固提交 `f7d75e7`，定位标签 `coordination-round4-integrated-v1`。存储 37+55 项、策略服务真实 PostgreSQL/helper 测试、Runtime 测试/vet、网页 24 项/构建通过；对合成后的真实 API 另跑 **9 项网页接口测试**，主模板 **5 项 Terraform mock provider 计划检查**通过。

本机完整往返通过：新用户→NamespaceReady→公开 Home 申请/真实 Runner→Home Ready→helper/可信绑定→webhook→Pending/Running→确认停止和退账。四个场景为 CPU Running、CPU Pending 时停止、Basic 获批 GPU、停止确认后再启动；包含重启/LIST 故障与错误构建拒绝。新增并发重复兑现、旧 Pod 误释放回归已修复；默认 all 模式的准入路由和候选服务地址已纠正。试点改规格/不同 build 必须先停并确认释放，防止提前借用旧实例额度。详见 [第四轮统筹报告](reports/COORDINATOR-R4.md)。

现在可[验收网页](coordination/PORTAL-PREVIEW.md)：4182 是隔离 API/数据库的测试环境，能真实提交/审批，Coder/Kube/配额仍为模拟。技术路线仍为 [官方 Coder + 独立 Lab 服务](coordination/ADR-002-OFFICIAL-CODER.md)。官方 coderd 兼容性、helper 运行包、TLS/CA/内部网络、真实集群/卷/硬配额和备份迁移尚待候选准备及联合验收；不能将本机通过等同上线。所有 [root 与集群写](coordination/PRIVILEGED-OPERATIONS.md) 未执行。以下为原交接的已上线状态与待办。

更新于 2026-11-14（新加坡）。现网基线仍为一台控制节点 `lab-control-01`，两台 T4 计算节点 `lab-t4-01`、`lab-t4-02`。控制面扩展规划见 [控制面和高可用](CONTROL-PLANE-PLAN.md)。

## 已上线

- [内网入口](https://coder.lab.internal) 使用本地用户名和密码。管理员可省略邮箱创建账号，大小写不同的同名会被拒绝。建号、改密和重置接受 5 到 64 个字符。密码哈希保存在 Coder PostgreSQL。新版已实测用户名登录、5 位纯数字建号和管理员重置。
- 工作区按需填写 CPU、内存、GPU 数量和 scratch 大小，可自动调度或选指定计算节点。单个 Pod 的 CPU、内存和 GPU 在同一台节点分配。已实测两台 T4 节点调度、跨节点自动调度和个人卷挂载。
- `Cluster` 向登录用户展示各节点的 CPU、内存、GPU 调度分配和实际用量，以及逐卡型号、显存、利用率和文件系统容量。匿名请求会被拒绝，响应只提供资源状态。
- Web Terminal、Coder SSH、桌面 VS Code、浏览器 VS Code、JupyterLab 和仅所有者可访问的浏览器端口预览已验收。JupyterLab 已验证保存、内核 WebSocket 和工作区重启后读回 Notebook。浏览器预览依赖内网 DNS 与实验室 CA，Mac 代理需为 Coder 域名及应用子域配置直连例外。
- 工作区使用 `/home/<用户名>` 挂载个人卷。卷按不可变账号 ID 绑定，同一用户的多个工作区共用个人环境。Stop 和 Delete 均保留个人卷。已实测重建后文件保留。公共数据与模型卷只读。
- 同账号工作区可通过 `WORKSPACE_DNS_NAME` 在同节点或跨节点建立 TCP 直连。Calico 保持跨账号隔离。四卡分布式训练尚未验收。
- NFS 和 CSI 已在两台计算节点验证。ext4 项目配额启用后，真实写入越限返回 `EDQUOT`，并验证跨 UID 隔离、共享卷服务端只读和重建后文件保留。[存储操作手册](../deploy/storage/README.md)

## 待完成

- 建号后自动开通带硬配额的个人卷，并把卷绑定到账号 ID。当前仍需管理员在后台准备。已确认 Bob 的账号存在，`beige-hamster-30` 因缺少个人卷绑定停在预检，未创建 Pod。
- 将 Coder PostgreSQL 从 `emptyDir` 迁到持久存储并复验恢复，保留账号、工作区和模板 ID。现有 Coder 服务和节点遥测运行文件仍需在 Pod 重建时重新填充，待打包为可重建的镜像。
- 工作区 `/scratch` 当前使用计算节点的系统 SSD。大容量临时盘迁到独立数据 SSD 的方案尚待验收。
- 验证包含修复的 Kubernetes Terraform provider 版本。2.38.0 曾在创建超时后保留不完整状态，导致工作区删除需要人工处理。
- 按需要完善账号权限分级与分布式训练验收。

## 验收与回滚记录

本机 `target/coder-password/` 和 `target/coder-username/` 保存账号验收与回滚清单。`target/coder-notebooks/` 保存 JupyterLab 和应用预览验收。`target/coder-node-choice/`、`target/coder-web-ide/` 和 `target/coder-persistent-home/` 保存节点选择、浏览器 IDE 和持久个人卷验收。

[Coder 部署和工作区手册](../deploy/coder-pilot/README.md) · [集群看板构建与回滚](../deploy/coder-pilot/cluster-dashboard/README.md)
