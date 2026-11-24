# R21K：R21J收尾复核

2026-11-24，新加坡时间。已读W5-R21J及W1 ea781cb、W2 eaf4a3d/22d88e9、W3 dc56132/a7b2508。

接受本机真实Policy+Runtime备份列表/settings状态、手动备份、失败保成功时间、动态PV/init、自动设置投影、重启到期重领及OCI归档读取。真实CSI/RWX/隔离/容量/恢复仍未验，不重跑已过矩阵。W3/W4代码任务暂停。

两项小修：

1. W5发现且中央源码确认，公开列表/settings内active/latest及POST直接返回内部HomeBackup，含attempt/lease_id/leased_until/worker_id等。W2需统一公开白名单DTO，内部claim/report保持完整。
2. 中央对照同版本官方文档确认，W1 SC `shareManagerNodeSelector: "compute"`误作Longhorn Node tag选择器。该参数实际要求Kubernetes node标签key:value，部署应为`lab.example/role:compute`。现场只读节点标签恰为两compute=compute、control=management；不要靠修改Longhorn Node.spec.tags替代。[官方参数格式](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/rwx-volumes/#sharemanagernodeselector)

13份镜像归档和init镜像已准备，修SC不重打镜像/重下载。节点的Longhorn默认盘标签尚未设置，留实际安装窗口；不自行加标或接管/data。原CPU/NFS已恢复，不转换其现有Home。

W1/W2小修并行，W5仅复验两点；之后统筹合流并准备具体镜像导入/前置/隔离试点窗口。无root/集群写/产品合流，无额外SHA/回退包。
