# R22材料复核：NAS试验可准备，新用户准入范围需小修

2026-11-25，Asia/Singapore。已读W1 58ad571、W2 ae6a31a/1989e30、W3 9376796/4688569和中央未提交W5-R22.md。W1新目标/测试class/独立备份恢复边界接受，已按所属范围合入fb556df。W2真实随机PG/HTTP的Home初始化/备份隔离接受；不重跑旧回归。

## 新用户执行包尚缺两处

现场只读确认lab-runtime-workspace的3个webhook与lab-runtime-static-pod/static-workload的2个VAP，其namespaceSelector都显式owner-id In旧两UUID；Binding本身没有selector。W3 README只追加Runtime owner且要求namespace selector不变，实际新owner会落在5项保护外。必须精确保留旧owner并追加A/B，不能去掉作用域或扩大到全群；同时先取得账号UUID再追加保护，随后等待NamespaceReady。

A预算总2Gi也不足以同时启动原要求的两个各1CPU/2Gi工作区，统一A总4Gi/B总2Gi，Home仍1/2Gi、GPU/scratch0。原W2/W3并行小修，完成后原W5按R22F两点追加验；W1/W4暂停，不新worker、不重跑全矩阵或重打镜像。

## 可以独立推进的NAS试验

统筹基于已接受W1材料准备 `target/prepare-nas-r22-roundtrip`：新增nas-main、独立namespace、测试与恢复class、1Gi源卷/1Gi恢复卷、非root两个测试Pod、Snapshot/Backup，共11份显式对象及Longhorn自动生成组件。已有CPU镜像在两compute缓存均实查存在，无下载。实际标记文件/fsync→新NAS真正Completed→修改原标记→独立恢复读回备份时点；不做额外SHA对账。

操作入口 `tools/nas_roundtrip.py` 默认只读，显式execute才创建；新资源名已存在则拒绝盲目覆盖，失败保留资源与证据。成功仅清两测试Pod，保留两卷合计2Gi与备份。当前default URL/正式class UID和参数/四旧PVC UID及完整spec均受保护，不切正式class或用户Home，不动NAS网页规则、旧NFS及兼容路由。

namespace/BackupTarget/测试class通过真实server dry-run；其余Pod/PVC/NetworkPolicy规格在既有隔离测试namespace以server dry-run验证（新namespace尚不存在），完整只读预检通过。先前停机前CPU Pod名已不存在，现场两旧owner namespace当前无Pod；新基线据实为空，不重建工作区或声称旧Pod仍Ready。

当前没有创建nas-main/namespace/卷或写NAS；NAS试验准备完成，首次Longhorn写新NAS的具体范围留用户确认执行。它不依赖W2/W3新用户小修。新用户Home阶段仍待两个小修及新身份输入，不把W5材料检查当整体现场通过。
