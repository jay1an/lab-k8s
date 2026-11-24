# 原W1：补齐可离线完成的Longhorn材料和缓存

现在与W2/W3/W4同时开始，沿用`/home/jay1an/coder/worktrees/w1-platform-storage`，只改`deploy/longhorn-pilot/`、自有下载材料及报告。先读中央`docs/coordination/workers/ROUND21F-OFFLINE.md`。

R21报告说14镜像，但实际`image-list.txt`为0行。请修成从所选1.13.0官方chart/配置得到的真实版本化清单，核对实际启用的V1/RWX组件。复用已缓存chart，镜像及所需节点依赖现在即可下载，不等compute上线，不再等额外批准。按原镜像源优先、总≤5MB/s、中央`/home/jay1an/coder/development/target/image-download.lock`单下载队列；不改全局代理/系统源，不自行安装导入。已有下载任务不重来。

先更新`HANDOFF-R21.md`的小提交：从所选版本官方chart/CRD提供准确Snapshot/Backup/RecurringJob创建及状态字段、owner/task关联方式、RWX扩容观察条件；不要只写“待现场确认”把可离线确定的schema留空。

离线渲染核对manager/CSI及系统管理的engine/replica/share-manager放置；control不做副本，系统盘排除，两个核验UUID的`/data/longhorn`失挂不回落根盘。补需要的真实values/调度设置，不能仅凭UI/manager selector宣布全部数据面已受限。保持单副本、Retain、扩容和control临时NAS备份目标。

交真实缓存路径、完成/未完成项、准确离线渲染及未来安装命令；不承诺节点已安装，不造额外SHA清单/全平台安装器。缺缓存说明具体缺项，原缓存保留。报告`docs/reports/W1-R21F.md`。
