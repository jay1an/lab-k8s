# NFS 静态卷试点接入

试点使用控制节点的 ext4 项目配额盘和两组独立合成身份。NFS 在确认的内网 IPv4 上提供 v4.1/v4.2 TCP 2049，防火墙仅允许计划内的计算节点。CSI 插件第一批只调度到选定的试点节点。

## 主机准备

`scripts/storage/prepare-nfs-pilot-host.py` 校验计划中的节点、Linux amd64 OCI manifest 及所有归档和配置的 SHA-256。管理员执行时先把文件复制到 root 保护目录并再次校验。镜像以 digest 导入 containerd，最后从 CRI 按同一引用读回。

控制节点通过已有存储工具准备合成用户的项目硬配额和公共目录。配置专用 nftables 表，启用 NFS 前检查规则和绑定地址。UFW 已启用时可加入精确试点允许项。NFS 的 systemd 单元依赖该防火墙服务。目标机 APT 模拟确认仅需安装已校验的本地包后，由 dpkg 安装。准备结束时核对实际监听地址、NFS 版本和每个活动导出。

回滚记录位于控制节点的 `/var/backups/lab-storage-maintenance/nfs-pilot-<plan digest 前缀>/`。`--resume-nfs` 适用于已完成目录与防火墙准备、尚未成功启动 NFS 的同一计划。续跑会比对 root 所有的文件、活动防火墙表和保存的计划。发生差异时先核对现场。

## CSI 与验收

用官方 NFS CSI v4.13.6 chart 渲染 CSIDriver 与节点 DaemonSet，固定三个 Linux amd64 镜像 manifest digest。试点渲染产物和镜像记录位于本机 `target/nfs-pilot/`。CSIDriver 使用 `fsGroupPolicy: None`、`attachRequired: false` 和 Persistent。静态 PV 由运维准备，节点插件使用专属系统 Namespace，ServiceAccount 和 Pod 均关闭 API token 自动挂载。试点只安装节点插件。[NFS CSI 发布](https://github.com/kubernetes-csi/csi-driver-nfs/releases/tag/v4.13.6)

准备完成后读回 DaemonSet Ready 与试点节点的 CSINode 注册。从计算节点核对 NFS TCP 连通，再用 Restricted Pod 验证真实 PVC 挂载、硬配额 `EDQUOT`、跨 UID 拒绝、公共只读及 Pod 重建保留。使用客户端请求为读写的临时公共卷另测服务端 `EROFS`。以同一计算节点的宿主机连通作为正向对照，验证默认拒绝策略阻止普通 Pod 直连 NFS。

跨 UID 探针使用 `workingDir: /`。CPU 镜像默认工作目录是 `/home/dev`，外部 UID 会在容器启动时被拒绝进入该目录。显式设置工作目录后，探针可以分别验证对 home 的读写均返回 `EACCES`。

## 回滚

先停止试点 Pod 并确认挂载释放。移除本次创建的 CSI DaemonSet、ServiceAccount、Namespace 与驱动对象前，复核没有新增消费者。需要退回主机时，先停止并禁用 `nfs-server.service`，再停止试点防火墙单元。归档本次专用的导出、NFS 配置和 systemd 文件，按保存记录核对并撤销本次 UFW 规则，最后重载 systemd。保留已导入镜像、配额绑定和用户数据。
