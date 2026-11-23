# 原 W3：组合 SSD 试点平台与阶段执行包

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 原分支，从 `fb458dd` 继续，不新worker/分支/工作树。中央 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16P-REVIEW.md`、`docs/coordination/workers/ROUND17-SSD-PILOT-PREP.md`。原业务修复与class/config目标接受，本轮做实际组合产物，不重新设计协议。

冻结输入：W1 storage `2817c38`（稍后交R17真实入口）、Policy `e9262a6`、Runtime/CPU模板 `fb458dd`、Portal `0b3cde2`。用指定ref归档组合自有新目录，不直接覆盖中央产品或其它worker源码，保留原已通过CPU/鉴权/Home行为。W1/W3同时开工；先消费现有来源完成离线组合，最后接W1明确入口/handoff。

1. 形成可构建/运行的Policy、Runtime、helper和受控CPU模板组合，必要时包含已接受门户SSD界面产物；复用实际缓存制品/依赖，不重下Coder/provider/工具镜像。构建控制服务镜像允许用户态工具；真实OCI制品/可导入信息如实给出，不编造摘要。不默认开启GPU/Scratch，不改旧用户角色/Home额度/现有验收workspace。
2. 新SSD候选overlay必须实际选中 `LAB_RUNTIME_SSD_STORAGE_CLASS=lab-ssd` 并包含匹配StorageClass清单和驱动/resizer依赖，不能把空默认值或孤立YAML当已接通。离线最终对象确认PV/PVC/class/Retain/RWX/driver一致；CSI是否已安装/实际支持仍待现场预检，不读取集群或盲目重装旧驱动。
3. 平台阶段计划：输入/能力预检、当前Policy schema到候选的迁移与回退边界、可信backend/统一身份/预算登记、W1后端就绪、限定两测试owner namespace的Controller/准入/网络、模板helper启用、最后用户小容量验收。真实DB/Secret只给引用和后续操作者读取方式；用合成库演练迁移，不能访问真实库或SQL seed READY。缺UUID/POSIX/预算/镜像/Secret/能力时明确阻断且不输出伪可执行绿状态。
4. NFS允许受控node/CSI挂载，普通workspace不能直RPC冒用UID。给出最小网络/导出/必要宿主防火墙计划和验证命令，不为挂载而整段Pod放通2049/hostNetwork/特权；不把root_squash当完整身份隔离。现有Home及其NFS导出不动，NAS不加入K8s。静态网络规则存在不代替现场抓包/拒绝证明，失败必须不开放SSD。
5. 准备默认只预检/渲染、显式执行才写入的阶段工具和准确运维说明；实际apply/镜像导入/root命令都留后续用户批准窗口。回退保留Home、个人盘和备份，只撤本次服务接线/候选对象白名单，不能删namespace/PV/PVC/个人文件或恢复旧schema覆盖新数据。

产物写 `target/ssd-pilot-r17/platform-<id>`，小handoff采用共同约定，W1包就绪后记录明确对应版本。交 `docs/reports/W3-R17.md`，提供候选组合来源、包路径、实际编译/离线渲染/迁移合成验证、阶段对象与root清单、缺少的现场输入、保数据回退及联合测试路径。正常来源ref和必要OCI身份即可，不做重复全树SHA/旧认证HomeGPU矩阵。

不得root/SSH/kubectl（含只读现场）/真实库/Secret/实际/data/用户workspace/节点导入/网关写/部署/自动消息；不读取中央.kube/private，不新worker。若需要当前现场非敏感状态，列最小具体字段由统筹补；不要猜当前镜像/组件状态。必要新下载按缓存/大陆镜像优先、代理最后/总5MB/s规则，无必要不下载。W5收到两包后验，用户sudo不在本轮。
