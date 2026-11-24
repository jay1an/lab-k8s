# R21J：R21H验收收口

2026-11-24，新加坡时间。已读W5-R21H与W1 966cbd7、W2 82bfdee/9f7f6c6、W3 034e0e1/f61f913。三节点、旧CPU workspace及NFS现状正常；Longhorn仍未部署。无root/集群写/产品合流。

接受本机真实Policy+Runtime的动态PV初始化→READY、手动备份→成功时间、真实desired→RecurringJob、init准入拒绝及W1 OCI标准读取。接受范围为本机模拟CSI，不等于真实跨节点通过。

两项W5失败已核源码：

- `store/home_backup_list.go`多SELECT租约4列但Scan未接收，非空GET列表500。
- settings GET/PUT直接返回不含target_configured/target_state的Store DTO，与handoff不符，已配置目标的页面仍无法判断。

补一条未独立验证的长任务恢复：当前Runtime持有pendingBackup，未见依据LeasedUntil续租/重领；report 409后只在成功时清task。需模拟跨10分钟及重启，不能让长备份永远重报旧lease。先小复现，必要时原W3最小修，不扩全矩阵。

W1 OCI读取已过，下一步仅把13 layout转可导入归档，带已存在的init镜像及主机前置。另核对HOST-PREP所谓“无独立SC shareManagerNodeSelector保证”：所选1.13官方文档明确支持该SC参数，应按实际源码/渲染配置落实compute-only，不只事后看Pod位置。[官方说明](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/rwx-volumes/#sharemanagernodeselector)

原W1/W2/W3小任务并行，W4暂停，W5只复验两个接口和到期恢复，见ROUND21J-UI-AND-PACK。通过后由统筹合流和准备具体安装窗口；不提前给用户执行尚不完整的sudo部署包。
