# R21P：Longhorn基础部署完成，修正NAS自检误报

2026-11-24，新加坡时间。沿用用户已明确授权的R21M基础阶段，没有再次审批或开启worker。

## 实际完成

- 用户终端输出证明两compute各自node_prepared=true/images_verified=14，挂载UUID符合各自/data；此前OCI导入问题关闭，无重新下载或重传大归档。
- 两compute设置默认磁盘资格；Longhorn 1.13.0 Helm release revision 1实际deployed，时间23:12 SGT。
- 26个Longhorn/CSI Pod全部Ready，节点仅lab-t4-01和lab-t4-02；两个Longhorn Node及各自/data/longhorn磁盘Ready/Schedulable。control不放副本，系统盘未纳入。
- lab-home-longhorn实际创建：driver.longhorn.io、Retain、可扩容、单副本、disabled locality、share-manager仅compute。
- control NFS active，10.0.0.179:2049监听，专用exports片段及/var/lib/nfs/etab活动导出均含两compute。Longhorn BackupTarget default从lab-t4-02确认available=true，目标nfs://10.0.0.179:/data/lab-longhorn-backup。
- 旧member CPU Pod仍在t4-01 Running/Ready；未修改现有Home/PVC、账号、数据库或网关。

## NAS超时原因及修复

host_prepare.py在exportfs完成后，尝试control连接自身10.0.0.179:2049。现有访问规则只接受compute客户端，自连接超时导致末尾误报。导出并未失败，实际Longhorn客户端可用，因此用户无需重跑NAS步骤。

运维脚本改读本地ss监听，拒绝仅loopback/错端口/查询失败；不再将自连接作为NAS就绪条件，不改防火墙。16项针对检查通过，实际本机监听检查通过；源码及准备包脚本同步。不把监听通过当成真实备份/恢复成功。

## 下一门槛

两compute均报MultipathdIsRunning；官方提示multipath可能占用Longhorn块设备，见https://longhorn.io/kb/troubleshooting-volume-with-multipath/ 。需要用户通过SSH/sudo查询show maps及lsblk确认是否实际使用，再处理兼容性；未盲停、flush或套用全盘黑名单。dm_crypt未加载另行记录，本轮使用未加密V1卷，不为可选加密检查增加现场操作。

用户随后已回传两台查询：show maps均只返回ok，无映射条目，lsblk只有sda系统盘和sdb1 /data，无mpath设备。统筹复读两Longhorn Node仍报同一告警。OPERATOR已给出仅这两compute的systemctl mask --now multipathd.service multipathd.socket，停用并阻止socket/udev自动激活，不flush、不操作磁盘、不重启节点。节点sudo仍需用户终端，当前尚未执行，不声称告警已清除；完成后读取Longhorn条件。无新worker或新的下载/校验轮次。

基础设施通过不等于真实Home链路通过：RWX跨节点读写、容量/扩容、跨用户隔离、停止/重建持久化、NAS备份恢复及平台控制服务新版本仍待下一阶段。没有创建新测试Home/工作区或转换旧Home。

现场快照：target/prepare-longhorn-r21m-foundation/verification/foundation-live.json；准备包状态及cluster-commands已更新为实际执行，不覆盖W5未提交报告或.kube。

## 兼容性处理完成及下一阶段准备

用户已回传两compute的multipathd.service/socket均inactive/masked。Longhorn 1.13的环境检查间隔1800秒，见固定版本源码https://github.com/longhorn/longhorn-manager/blob/v1.13.0/controller/monitor/environment_check_monitor.go 。初读旧告警仍在；统筹先确认实际Longhorn卷列表为空，再依次删除并等两个manager重建Ready，触发正常环境检查，没有exec进入特权Pod或操作宿主。

实际读回t4-01于23:55:29 SGT、t4-02于23:56:32 SGT的Multipathd条件均True；26/26 Pod Ready，备份目标仍available=true，旧CPU Pod Running。无须再跑主机命令。dm_crypt仅本轮未用的加密检查，仍如实记录。

准备deploy/platform/longhorn/rwx-smoke.yaml及RWX-TEST.md，目标包target/prepare-longhorn-r21q-rwx-smoke：独立namespace、1GiB RWX PVC、隔离网络策略、两个分别在compute的非root测试Pod，共5对象；复用已导入镜像，无下载。client dry-run通过，真实集群确认目标namespace尚不存在；不把客户端检查当服务端/CSI验证。范围只测双向文件读写、停止一个另一个继续、重建保留同PVC文件，结束删两个测试Pod但保试验卷；平台用户隔离/容量写满/备份恢复不在此次通过范围。基础授权原本排除新建试验卷，准备完成后需明确本测试阶段确认，当前未apply。
