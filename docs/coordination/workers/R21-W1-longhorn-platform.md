# 原 W1：Longhorn 基础和前置资源

现在开始，与W2/W3/W4并行。原工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`。先读中央 `/home/jay1an/coder/development/contracts/R21-LONGHORN-HOME.md` 和新方案，忽略旧目录配额维护派工；本轮不再做自制磁盘维护执行器。

只改新的 `deploy/longhorn-pilot/` 及自己报告，必要时复用下载工具。目标是可供统筹部署的**官方Longhorn隔离试点材料与真实可用缓存**：

1. 按官方主源选与K8s v1.36.6/Ubuntu24.04/amd64兼容的稳定版本，优先核验V1+iSCSI+RWX；固定版本标签，不直接用latest。立即交小handoff：版本、准确StorageClass参数/CRD备份字段、依赖、镜像清单。不要等镜像全下载才交。
2. values/StorageClass限制两compute `/data/longhorn`，单副本、RWX、Retain、扩容；默认不创建系统盘数据目录，control不放副本，share-manager数据面只放compute。核验UUID/挂载丢失拒绝落根盘，使用官方清单与简短预检，不格式化/tune2fs/project quota。
3. **control `/data`是确定的临时NAS**。为新公共数据/Longhorn备份提供专用子目录和受限NFS导出计划，保现有控制服务；NAS不入集群。给官方Helm/依赖安装/新导出所需准确操作及影响，默认不执行。后续真NAS只换target。
4. 盘点缓存后，下载所选版本真正需要的Longhorn镜像/chart/前置依赖至自有目录。只你下载：可信国内镜像优先，官方直连次之，必要时代理 `10.0.0.180:7890`；中央共享锁 `/home/jay1an/coder/development/target/image-download.lock`，总≤5MB/s/单队列。沿用现有缓存，不清镜像、不改全局代理/系统源；APT可复用control已有USTC配置到任务私有目录。不做额外SHA清单/镜像摘要报告。
5. 交真实缓存路径、最小部署/前置包、缺项列表。官方preflight若会创建Pod/DaemonSet，worker不能在现网运行。仅离线渲染和本机读文件测试；不写一大套安全模拟框架。

你不sudo/SSH/kubectl现网、安装主机软件或改数据；下载是本轮新授权的自有目录动作。已有计算盘身份/OS/网速事实直接复用，别让用户重做三份盘点。新小handoff交 `deploy/longhorn-pilot/HANDOFF-R21.md`，完成报告 `docs/reports/W1-R21.md`。W2不等你，W3最终配置等此handoff；不用新worker。
