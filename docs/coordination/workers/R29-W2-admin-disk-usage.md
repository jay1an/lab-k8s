# 原W2 R29：管理员详情复用本人盘的有效用量观测

沿用原树/分支，中央当前032d16f（本轮说明随后提交），保留自己的文件，不新worker。
仅Policy管理员用户详情的Home用量读接线与相关测试，不改helper/R28、容量任务、计量算法或存储。

现场GET /admin/users/<r22b UUID>返回home.disk_usage缺失，HomeCard所以报未知；同用户
/me/home实际有fresh的disk_usage。当前观测B total=2040528896/used=0/available=2023751680，
这些是既有采集值，不代表本轮重新验证了文件写入计量。不要把管理员缺字段误当真实零。

让受保护的管理员GET /admin/users/{id}返回home.disk_usage，结构/状态与现有/me/home相同：
status、total_bytes、used_bytes、available_bytes、observed_at、source。优先复用已有持久缓存，
按**目标用户UUID+当前Home卷实例**读取，不用管理员自己的盘，不拿旧卷缓存套新卷。
保持fresh/stale/unavailable语义、原采样时间；无有效观测仍null/未知，stale可返回上次有效值。
不为了管理员读数新建高权限账号/token、exec用户Pod、挂盘/列用户文件或扩大全局Coder权限。
管理员权限仍检查，普通成员不能读他人详情。不要在列表页发N次远程Agent请求。
Home.updated_at继续表示配置状态，不用“现在”伪造采样时间；容量/备份/额度字段保持。

只补目标测试：A/B不同卷不会串；普通成员403；同卷fresh/stale与成员字段一致；无观测/卷已换
不返回假0或另一份盘。若DB测试必需，用自有随机库，不连共享库；无须旧完整矩阵。
交小提交及docs/reports/W2-R29.md，给W4一个脱敏响应样例；不部署、读真实账号/Secret/
集群或用户卷，不下载/重编镜像/新SHA审计。R28 helper已经现场安装，不重做或重新发布它。

与原W4可同时开始，最后合流；W4共享HomeCard本来已消费disk_usage，不必等UI改后再开工。
W1/W3/W5暂无新任务，不自动发消息、不新分支/worker。
