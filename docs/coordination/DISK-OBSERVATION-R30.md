# R30：补齐无工作区时的旧盘用量，显示真实存储位置

2026-11-29。中央现场版本：Policy/Portal R29、Runtime R26、模板 c2e、helper R28。
用户要求解释 r8-admin 的100GiB盘用量未知，并显示虚拟盘实际落在哪台节点。

## 本次只读核实

- r8-admin UUID 913005cc-de2e-4ecc-a987-8dd770bcaf98，无任何工作区。
- Home READY，100GiB，enforce=project_quota，project_id=100000，UID/GID=10000。
- PV lab-home-913005ccde2e4ecca9878dd770bcaf98，nfs.csi.k8s.io，server仍是
  10.0.0.179兼容地址，share在控制节点/data/lab-storage-platform/users/下；不是Longhorn。
- /me/home 的 quota.used_bytes=null，disk_usage=unavailable；现用量主要取Agent元数据，
  没有样本/持久缓存则未知。R29只补管理员查看已有样本，未实现旧后端的独立采集。
- r22a/r22b已经Longhorn。不要将“两个试点已迁移”解释成所有历史账号均已迁移。
- 两计算节点的Longhorn盘均仅/data/longhorn，当前并未满。本次未执行迁移/扩容/启停。
- 证据：target/review-r30-admin-disk/{admin-own-home,admin-own-workspaces,backends}.json。

## 实现边界

1. 旧NFS项目配额：复用受控存储执行器/可信quota-helper的只读内核读数，按已登记owner、
   volume、project绑定。定时采样不依赖用户创建或运行工作区；读取失败保持旧时间/过期或未知。
   不重新配置Home，不改权限/配额，不遍历文件，不用整个/data的df冒充个人用量。
2. Longhorn：沿用有效的Agent文件系统用量与持久缓存；停止后展示最后一次有效样本及原时间。
   无首次样本仍未知；不为了读数创建Pod、强制挂盘或启停用户工作区。
   Longhorn actualSize含快照，不可直接当作用户文件系统已用。
3. 增加真实存储位置观测：owner Home→PVC→PV→Longhorn volume→当前replicas→disk路径。
   读取实际副本位置，不能用workspace node、share-manager node或卷的currentNodeID代替。
   NFS由受信后端登记映射控制节点/data；不能只据IP字符串猜节点。
4. 对外最小新增 home.storage_location：status=fresh/stale/unavailable，kind=longhorn/nfs，
   nodes=[{name,disk_path}]，observed_at。NFS也可使用nodes表示服务端数据位置；不暴露其他用户
   路径、Secret或完整集群库存。W2落正式契约；W1/W4按此做fixture，变动须在交接写清。
5. 旧NFS内核用量可走 home.quota.used_bytes 并增加独立 usage_observed_at/source/status，
   或由W2复用兼容观测结构；先固定接口再联调。必须保留project_quota与filesystem度量区别，
   不伪造total/available，不以配置更新时间充当采样时间，null与0区别保留。
6. 页面显示后端、数据所在节点/盘路径、观测时间；正常成员只见自己的，Lab管理员可看目标用户。
   备份在NAS与当前副本位置分别表达；副本迁移或增加后位置列表随实际观测变化。

## 工作顺序

原W1/W2/W4可同时收提示词：W1实现采集器/位置producer；W2先固定兼容契约和受保护接收/读取；
W4先用约定fixture做页面。真实合流验收顺序W1→W2→W4，W2最终接线等W1真实产出，
W4最终接口联调等W2。W3/W5无本轮任务，不开新worker、不自动消息。

worker只写各自目录与小范围测试，使用合成数据，不sudo、不部署、不读真实账号/Secret/个人文件。
中央验收后才准备必要的服务/执行器更新；本轮不自动迁移r8-admin、不改容量/预算、不启停工作区。
NAS仍192.168.1.201，控制节点192.168.1.205，两计算节点.210/.211；保留旧NFS兼容路由。
避免历史全矩阵/全包SHA审计/无关重构与下载。

## 容量说明（不在本轮执行容量操作）

个人盘额度用满与承载它的物理SSD用满是两种问题。前者有空间时扩PVC；后者先腾出安全空间、
迁移完整副本到有足够容量的盘，或增加数据SSD/节点。现V1单副本不把多盘零碎余量自动条带拼接。
NAS备份不能增加个人卷可写容量；单副本不能承诺磁盘写满后自动无损迁移。
容量/快照/物理余量应分别考虑；根盘永不纳入存储池。实际容量操作另行明确目标和验证窗口。
