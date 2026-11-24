# 原 W3：RWX Home CSI接线、身份与工作区挂载

现在开始，沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`。只改 `services/lab-runtime/`、受控workspace模板/部署接线和自己的报告；不再修R20维护执行器。读中央 `/home/jay1an/coder/development/contracts/R21-LONGHORN-HOME.md`。

先实现Controller/模板结构和目标测试；最终字段接W2 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r21/HANDOFF.md`，版本/参数接W1 `/home/jay1an/coder/worktrees/w1-platform-storage/deploy/longhorn-pilot/HANDOFF-R21.md`，不等W1全下载。

- 在owner namespace维护独立 `home-<uuid32>` RWX Filesystem PVC，class `lab-home-longhorn`，不再为Longhorn建静态NFS PV或project quota。PVC不归workspace所有，stop/delete其中一个不删卷或detach其它挂载。
- 确保Namespace/PVC可在Home未Ready时受控建立，初始化仅针对新空PVC，按登记UID/GID核验访问；不得递归chown现有个人文件、给普通Pod特权或全局关准入。观察真实CSI/PVC/卷/容量结果后回报W2，不只看期望参数。
- 模板将此PVC挂 `/home/<现有短名或登记别名>`，HOME/USER/NSS/Agent/VSCode/Jupyter一致；镜像工具不放将被遮住的Home。本人多个workspace跨节点共享；运行状态/临时缓存按workspace分开。未挂好不得回落空目录。
- 准入绑定owner/UID/claim/StorageClass，跨用户伪造PVC或UID拒绝。Longhorn share-manager仅计算节点；CSI/kubelet合法NFS与普通Pod直连RPC分开，按实际CNI验证，不以root_squash代替隔离。
- 通过已有K8s客户端读取/驱动Longhorn标准任务与备份观察（不用拉整套SDK），接W2DTO。control `/data`是临时NAS；手动/定期/停用卷备份与恢复材料明确，未配目标返回未配置，不造成功。

复用现有CPU模板/镜像/Agent链路，用K8s替身和真实Controller/HTTP做PVC幂等、两workspace共卷、stop/delete保留、错owner拒绝、增长与备份观察测试；只跑必要CPU回归。生成小型实际部署差异与真实RWX试点步骤，不重写全平台安装器、不整树SHA。

无sudo/SSH/kubectl现网/用户文件/真实Secret或主机安装；缺依赖交W1。只在自有临时数据测试。完成 `docs/reports/W3-R21.md`，小接线提交可提前给W5组合；W2/W4共享契约只读消费。
