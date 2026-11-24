# 原W1：只修share-manager节点选择格式

现在开始，原w1-platform-storage，只改longhorn-pilot及报告。读中央ROUND21K-TWO-SMALL-FIXES。

SC当前shareManagerNodeSelector="compute"，说明要求Longhorn Node.spec.tags=compute。这个解释错误：官方1.13文档参数为Kubernetes节点标签key:value（多项分号），不是Longhorn tag。改为`shareManagerNodeSelector: "lab.example/role:compute"`，更新HOST-PREP、IMPORT-MATERIALS及handoff，删除以Longhorn Node tags代替该selector的操作。两compute现有该K8s标签，control是management，不需现场变更。

按同版本官方实现/文档验证实际解析及匹配：两个compute通过，control拒绝，不仅检查字符串含compute。保持单副本/Retain/扩容/数据盘约束和其它已过配置。13归档/init镜像不变，不重打包/下载，无root/SSH/现场操作。短报W1-R21K。

依据：https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/rwx-volumes/#sharemanagernodeselector
