# R21T：三个服务已发布，历史实例观测仍需收口

2026-11-25。用户按“同意整个发布阶段则导入”的说明完成control三镜像导入并回报count=3；本阶段已获确认，后续同范围修正不再索取发布许可。统筹已完成Storage角色单key投影（内存处理、不落盘/日志）、两个ClusterRole及三服务更新，新增Policy迁移随启动成功。

## 已实际通过

- Policy、Runtime、Portal均使用本包导出OCI对应镜像，1/1 Ready/updated。
- Runtime init Pod create/patch/delete及Longhorn Volume读取权限有效；普通Coder provisioner在用户namespace和longhorn-system均不能写Backup。
- 门户整站旧静态覆盖已移除，直接返回新HTML；登录/退出单文件ConfigMap继续生效。
- 既有两用户Home和两试验盘共4份PVC完整spec/UID不变，原CPU Pod仍同UID且Ready；未创建/迁移Home、改账号/用户额度或网关证书。
- 使用现有公开CA且正常验证TLS：外部/lab/及身份JSON、Policy meta、IdP discovery均200，匿名/me为401。未用忽略TLS或伪装浏览器登录通过。

## 现场发现的循环问题（尚未通过）

Runtime日志每轮为policy accepted 1 of 2 observations; no release attempted。只读定位：

| 实例 | 预留状态 | 现场对象 |
| --- | --- | --- |
| 历史workspace 6616466c-be45-453b-ad63-5c2ca1ef83d5 / reservation 6c850f34-eddd-4971-be3c-432f9dac0f74 | RELEASED，owner/build与旧缓存相符 | 所有Pod/controller/job完整列表均无对象，无不可归属项 |
| 当前workspace 3aaf7f16-e95f-4e45-a454-40a120aa249f / reservation f5dc9cbf-62f8-4012-8922-cfadc99098e0 | COMMITTED | 原Pod Running/Ready |

真实Desired仍列全部5条历史binding且state均unknown；ConfigMap保存历史旧UID，Runtime继续生成旧missing。按实际行及RecordObservations校验顺序会命中inactive_reservation，这是定位推断，没有伪造/重发观察值获取ack。数据库查询明确BEGIN READ ONLY/ROLLBACK，凭据仅经既有受限helper内存/临时受保护pgpass使用并清理；未改账本/预留/binding/观测或ConfigMap，不清缓存掩盖。

证据均在target/prepare-home-r21t/checks/：published.json、live-deployments.json、public-https.json、recent-service-errors.json、runtime-desired-summary.json、observation-reservation-readonly.json、historical-workspace-live-scan.json、publication-result.json。总体state为services_updated_followup_required，不能用三个Ready代替功能闭环通过。Home/备份任务位于Reconcile尾部仍会执行，但真实Home联调暂缓。

## 最小后续及依赖

原W2/W3可同步开始：R21U-W2-active-desired.md修Runtime专用终结实例视图，R21U-W3-generation-fence.md修旧UID跨新代复用并补拒收原因；W2先小ref给W3，不加新JSON字段。两ref完成后原W5按R21U-W5-lifecycle-only.md只验这一链。W1/W4暂停，无新worker、下载、SHA或旧存储矩阵。

验收后统筹只重建两个控制镜像，并在当前已授权发布阶段续接修正；不再重建Portal，不重新提同范围审批。节点缓存仍须用户终端sudo导入修订镜像；到时给准确命令。现场最终要求连续两轮不再拒收旧实例、当前观察与严格释放保护正常、原Home/Pod及公开页面保持。
