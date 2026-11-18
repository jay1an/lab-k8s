# R14K实际Home接入：服务已接通，专用resume修目录并重试

私有包 `/home/jay1an/coder/development/target/prepare-home-r14k`，产品源码 `ba52af9`。

**最新步骤：helper路径修正已实际通过，内核配额启用、三unit active；Home因新根目录0700而失败。** 安装目录模式已修正并通过回归。现在使用专用续接命令（不重导镜像、不重做部署）：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-home-r14k/tools/home_ops.py \
  --bundle /home/jay1an/coder/development/target/prepare-home-r14k --phase resume --execute
```

它只修正新专用根目录为契约要求的0755（不递归、不更改个人Home权限），经正常OIDC/CSRF管理员接口重试这份失败申请，再读实际内核限额。失败任务历史、UID及文件保留。等待最后home_ready和kernel_quota_verified均true。以下host为首次安装过程记录，目前无需重跑。

现场更新：步骤1—2及安装准备已完成，两用户NamespaceReady均true；步骤3预检因helper的current符号路径而停止。已修为同一冻结release的真实路径，保留严格保护；用户可用下面同一命令续接，无需删除已安装版本或重新初始化。Home任务尚未启动，详见[最新记录](../reports/COORDINATOR-R14K.md)。

W1 NFS修订两组55项通过；W3路径修订及目标检查通过。整条controller已用真实Kubernetes API和实际Runtime账号验证，27次写请求全部dryRun=All，Policy回报仅到本机fixture。该检查没有创建Home，也没有把真实NamespaceReady置true。

本次主机步骤会：

1. 导入一个修正版Runtime镜像，更新已有Runtime并等待两名测试用户的真实NamespaceReady；
2. 创建最小存储RBAC和独立storage SA凭据，不复制管理员kubeconfig给执行器；
3. 在 `/data/lab-storage-platform` 和 `/var/lib/lab-storage` 建立独立目录，安装版本化执行器、回环连接和runner三个后台服务；
4. 处理管理员原有Home任务，由当前100GiB目标落实内核项目硬配额，配置独立NFS导出片段，创建Retain PV/PVC并回报；最后再次读取内核限额核实。

保留原预算/账号/任务/全部旧数据与导出配置。只重载NFS导出表，不停止共享NFS；网关、证书、Portal、Policy、模板/准入/工作区/GPU都不改。NAS不作为Kubernetes节点加入。

用户在 **lab-control-01** 终端执行：

```sh
sudo python3 /home/jay1an/coder/development/target/prepare-home-r14k/tools/home_ops.py \
  --bundle /home/jay1an/coder/development/target/prepare-home-r14k --phase host --execute
```

密码只在终端输入。中途的 `imported: true` 只代表镜像导入；请等待命令结束，最后成功应显示：

```json
{"runtime_ready": true, "home_ready": true, "kernel_quota_verified": true}
```

默认不带 `--execute` 只检查。本次会实际创建新Home，区别于此前单镜像导入；旧 `prepare-home-r14h` 包已阻断，不要重跑。

成功证据为包内 `evidence/{runtime-ready,control-ready,host-quota-ready,home-ready,host-executed}.json`；只有Pod运行或导入成功都不能当HomeReady。失败保留数据与现场日志，查看私有 `host-failure.json` / `control-failure.json`，不批量删卷/Namespace或还原整库。

需要暂停本次存储执行时只停止三个新unit，保留文件、配额、NFS导出、绑定和注册表；不要停止共享NFS。根步骤完成后统筹继续真实网页、另一测试用户Home、CPU工作区生命周期与权限验收。
