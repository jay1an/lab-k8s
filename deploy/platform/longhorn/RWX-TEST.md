# 隔离RWX基础测试（已执行通过）

2026-11-25用户确认执行本阶段，真实测试已通过：跨节点双向I/O、删除a后b继续、重建a仍同PVC/PV且三个文件保留。两个测试Pod已删除，独立1GiB PVC/PV及文件保留供下一阶段；不是用户Home，未切换现有工作区。详情见docs/reports/COORDINATOR-R21Q-RWX.md及target/prepare-longhorn-r21q-rwx-smoke/result.json。原准备/步骤保留供复现，不要对现有试验资源盲目重跑。

## 准确范围

- 新namespace lab-longhorn-rwx-test，restricted Pod安全限制及默认禁止Pod网络出入。
- 一份独立1GiB RWX Filesystem PVC，lab-home-longhorn、单副本、Retain；与真实Home和审批额度无关。
- 两个非root测试Pod，分别限定t4-01/t4-02；同一测试UID/GID 31001，共挂/home/lh-test。每个请求50m CPU/64Mi内存，上限200m/128Mi；Longhorn另创建所需share-manager/engine/replica。
- 镜像复用两compute已经导入的cpu-dev，imagePullPolicy=Never；没有宿主路径、特权、hostNetwork或服务账号令牌。
- 不配置备份计划，不改Policy/Runtime/Portal或真实账号、数据库、模板、已有Home/PVC。

## 执行及判据

1. 再读集群确认两节点Ready、class参数正确、Longhorn multipath条件通过；namespace已存在则停止，不接管不明对象。
2. apply同目录rwx-smoke.yaml，等PVC Bound、两Pod Ready。读取PV、Longhorn Volume及replica/share-manager落点，确认副本仅compute /data/longhorn，两个Pod在不同节点。
3. 在a通过Python写/home/lh-test/from-a.txt并flush/fsync；b读取相同内容，在不同文件写from-b.txt并fsync；a读取b内容。不能只测Pod Ready。
4. 停a后由b再次读写；从同一清单仅重建a，确认仍挂同一PVC/PV，a能读回两个文件及b在a停止期间写入的文件。
5. 删除本次两个Pod释放计算资源，保留本测试PVC/PV及文件供下一阶段扩容/备份/恢复验证；记录名称和状态，不能泛删namespace/PVC/Longhorn卷。

如果挂载或读写失败，保存本次事件/状态并停止；不转用hostPath/NFS旧Home、不运行host nsenter、不放宽现有准入或网络策略。

这里只证明真实CSI/RWX跨节点及Pod生命周期下的数据保留，不能声称已验证整套平台用户隔离、审批额度、写满扩容、NAS备份恢复或Coder/IDE接线。上述功能在后续独立步骤验证。
