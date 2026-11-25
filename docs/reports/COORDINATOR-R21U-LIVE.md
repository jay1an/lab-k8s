# R21U：两个后端更新的现场验收通过

2026-11-25，新加坡时间。用户要求恢复验证；本轮只读核验，未重复导入或发布，也未迁移 Home、调整额度或手改预留/缓存。

- 导入完成记录为 imported=true/count=2；Policy/Runtime 实际运行镜像均与本包一致，Ready/updated 各1。三个节点均 Ready 且可调度。
- 真实 Desired 仅剩当前 COMMITTED 工作区 3aaf7f16-e95f-4e45-a454-40a120aa249f，精确 build/reservation/revision 正确；旧 RELEASED 工作区6616466c-be45-453b-ad63-5c2ca1ef83d5不再下发。
- 两次真实数据库已接受 running 观测时间为 2026-11-25 09:25:34 SGT、2026-11-25 09:26:04 SGT；当前UID和身份一致，持久缓存last_seen同步推进。旧缓存保持原值，未继续产生missing，也未人工删除。当前预留仍COMMITTED，历史预留仍RELEASED。
- 新Runtime Pod自本次启动以来无reconcile failed/ERROR/no release attempted；两轮接受时间相差约30秒。此前每轮accepted 1/2的问题已在现场消失。
- 原CPU Pod仍同UID且Ready；四份PVC完整spec/UID保持且Bound。两名测试用户原Home仍READY，实际记录硬上限各100GiB。
- 使用现有公开CA正常验证TLS：门户新HTML、身份配置、Policy meta、IdP discovery均200；匿名/me按预期401。未用忽略TLS或伪装成真实浏览器登录通过。Longhorn BackupTarget available=true。

证据：`target/prepare-control-r21u/checks/lifecycle-1.json`、`lifecycle-2.json`、`lifecycle-result.json`、`public-https.json`、`storage-readonly.json`；PLAN已记services_published_observer_lifecycle_passed。原导入记录中的services_updated=false只描述导入阶段，不能误作尚未发布。

结论限于本轮后端修正及既有资源保持。真实用户Longhorn Home初始化、门户申请/备份/跨用户权限仍未执行；当前两份用户Home未切换。公开历史/workspaces的登录态HTTP未在本轮核对，W5原边界仍保留。全worker暂停，无新派工、下载、root或额外SHA。
