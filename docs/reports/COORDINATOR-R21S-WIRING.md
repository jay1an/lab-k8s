# R21S：发布准备发现两处Runtime接线缺口

2026-11-25。R21R真实存储试验通过后，统筹只读比较候选与现场，尚未更换镜像/账号/Home/Secret或改集群权限。候选业务来源仍为此前W1–W4已验模块及W2最后settings修订；不重复旧存储试验。

## 已确认

- 现用lab-policy、lab-runtime及lab-portal-candidate均1/1 Ready；旧lab-portal的0副本是历史退役，不是新门户故障。
- Runtime现场只有原runtime-role token投影，缺storage-role配置和Home init/Longhorn环境；Policy缺LAB_HOME_BACKUP_TARGET。这些是后续部署输入，不等于要重写W2/W4功能。
- 真正reconcile的Snapshot spec缺createSnapshot；真实API server dry-run仍缺该字段。固定v1.13 controller仅在相应bool为true时触发新快照，当前代码会有一直等Ready的风险。官方源码：https://github.com/longhorn/longhorn-manager/blob/v1.13.0/controller/snapshot_controller.go 。此次dry-run没有创建快照或真实备份。
- 正式kustomize使用rbac.yaml；它缺Runtime pods create/patch/delete和Longhorn volumes读取，并误给provisioner Longhorn CRUD。另份w3r21_rbac.yaml不在入口内且仍不完整。只读live can-i确认Runtime create pods/get volumes均no。Home init使用server-side PATCH，不能只补create/delete。

证据：target/review-r21s-wiring/render-check.json、snapshot-server-dry-run.json；其余为源码和部署公开元数据，没有读取Secret值。

## 派工及依赖

现在只发原W3的docs/coordination/workers/R21S-W3-runtime-wiring.md，小修生产触发字段和正式RBAC/定向测试。W3完成后发原W5的R21S-W5-runtime-only.md，只验这两处。不新开worker，W1/W2/W4暂停；统筹不代写业务修复。

W5通过后统筹合入小提交，再准备Policy/Runtime/Portal镜像和最小配置更新、分角色Secret引用及新Home联调范围。现有NFS Home同名PVC不能盲改StorageClass或删除重绑；联合试点身份/范围须在具体执行包确定。现在不提前部署一个仍有已知阻断的候选，也不索取主机sudo或发布许可。
