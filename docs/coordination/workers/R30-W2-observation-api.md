# 原W2 R30：存储观测接线、真实后端与位置契约

沿用原树/分支。读docs/coordination/DISK-OBSERVATION-R30.md；现网Policy/Portal R29，R28helper不动。
r8-admin旧NFS/project_quota/100Gi、无workspace、无Agent样本；不要自动迁成Longhorn或造0。

只负责Policy API/存储读接线和兼容公共契约。先给W1/W4固定小契约，约定见总计划：
home.storage_location={status,kind,nodes:[{name,disk_path}],observed_at}；旧NFS内核quota用量有独立
source/采样时间/fresh-stale状态，可复用兼容字段/现有缓存，避免不必要新表/新框架。
若新增迁移确必需说明原因和最小边界。不要把Longhorn actualSize当文件系统used，也不伪造剩余。

消费W1受控producer：认证用既有适当内部存储身份，校验已登记owner/volume/项目绑定及时间/数值，
不是让用户提交自己的节点/project/路径。与Task READY/Provision/Resize动作分开，观测不改Home状态、
配额、账本或工作区；过旧/失败/乱序不刷新采样时间，不用旧卷样本覆盖新卷。
不能单凭拥有内部token就接受任意未登记绑定；不添加公共写入、通用exec或高权Coder token。

/me/home和管理员目标详情一致消费当前卷观测；普通成员只读自己的，跨用户仍拒绝。
NFS真实backend_kind可兼容补齐，必须来自受信登记而不是仅用enforce字符串/固定IP推断。
位置来自W1实际replica/registry，不来自workspaces/spec；缺样本诚实unknown，不将管理员自己
的盘数据填给被管理成员。先用fixture实现，最终等W1 producer合流测试，交W4脱敏响应。

定向验证有/无workspace的NFS、已有Longhorn Agent路径不回归、同卷fresh/stale/无样本、
换卷/乱序/错误owner拒绝、真实0、成员与管理员授权及位置隔离；如需DB用随机自有PG且无skip。
不触真实账号/Secret/集群/个人卷、不部署、不改helper/模板/容量。提交与docs/reports/W2-R30.md。
与W1/W4同时发；先契约和API，最终接线等W1，W4最终联调等你。不新worker/自动消息/旧矩阵。
