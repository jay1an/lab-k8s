# R22：独立新NAS真实备份恢复通过

用户明确回复“执行独立 NAS 试验”，统筹已在该范围内执行，无sudo、NAS Shell、镜像下载或用户Home迁移。

- 新BackupTarget nas-main与旧default并存且均available。实际源/恢复Volume的backupTargetName均为nas-main，正式lab-home-longhorn class UID/参数未变。
- lab-longhorn-nas-test内新建1Gi nas-source，UID/PV dc737755-3364-4a4b-8fcb-3973e36aa5cb；非root UID31001写入非零唯一标记并fsync。
- 真实Snapshot ready、Backup r22-nas-source-backup Completed/progress100。状态记录backupCreatedAt为2026-11-25T16:06:07Z；实际URL：
  `nfs://192.168.1.201:/nas/longhorn-backup?backup=r22-nas-source-backup&volume=pvc-dc737755-3364-4a4b-8fcb-3973e36aa5cb`。
- 备份后修改源标记；由真实Backup URL恢复独立1Gi nas-restored，UID/PV bfb1adca-37d5-4bde-9f92-981d1cade44b。实际只读挂载读到备份前版本，原卷仍为备份后版本，脚本直接比较内容通过，不靠额外SHA对账。
- 两测试客户端Pod已删除，两个RWX/Retain PVC仍Bound，保留共2Gi逻辑容量和NAS备份。客户端删除后卷无需保持attached/healthy计数；不把detached的robustness unknown写成数据损坏或始终在线。
- default仍为nfs://192.168.1.205:/data/lab-longhorn-backup且available；四旧PVC UID/完整spec、正式class与旧Home保持，兼容路由未动。新基线两旧owner namespace无运行Pod，未自动创建工作区。

证据在target/prepare-nas-r22-roundtrip/checks/：target-ready、source-before-backup、snapshot-ready、backup-completed、result、final-preserved；PLAN状态passed_independent_nas_backup_restore。测试使用11份显式对象及Longhorn自动创建组件，未切生产class或默认目标。不要整段重跑或盲删两测试PVC/备份。

此结果只证明新NAS备份与独立恢复，不代表用户UID映射、跨用户隔离、真实用户Home、门户备份成功时间、自动RecurringJob和旧Home迁移已通过。新用户执行包仍按R22F：原W2总内存输入/原W3五个selector并集同时小修，之后原W5只验两点；W1/W4暂停，无新worker。
