# 原W2：R21U，修正Runtime期望状态里的已终结实例

继续原工作树`/home/jay1an/coder/worktrees/w2-round6-auth-evidence`及分支，当前业务95d0bc1、报告f26f35f。不新开worker/分支/worktree，不合整库统筹运维提交。只改services/lab-policy及自己的报告；不sudo/SSH/真实API或库/Secret/账号/个人文件，不下载、导入或重打镜像。

## 实际现场

新Policy/Runtime/Portal已经按用户批准发布，均Ready，公开HTTPS通过。真实存储RWX/写满/扩容/NAS恢复已过，不重跑。但Runtime每轮报policy accepted 1 of 2 observations; no release attempted。

统筹只读核对：历史workspace 6616466c-be45-453b-ad63-5c2ca1ef83d5，其reservation 6c850f34-eddd-4971-be3c-432f9dac0f74为RELEASED；所属user ef9e04e7-5ecd-4248-8d0f-00eaf4a11286，build 937defd4-a27c-44ed-9cc6-41a8f1af904e。它已无Pod/Deployment/ReplicaSet/StatefulSet/DaemonSet/Job/CronJob。但真实GET /internal/v1/runtime/desired-state仍下发它，Runtime持久缓存还有旧UID。当前真正运行的workspace 3aaf7f16-e95f-4e45-a454-40a120aa249f / reservation f5dc9cbf-62f8-4012-8922-cfadc99098e0仍COMMITTED、Pod正常。

证据只读：中央`/home/jay1an/coder/development/target/prepare-home-r21t/checks/`中的runtime-desired-summary.json、observation-reservation-readonly.json、historical-workspace-live-scan.json；无token或密码。统筹未改账本/observations/bindings/ConfigMap状态来清错。

## 小修范围

1. 查DesiredStateSnapshot（internal/store/runtime_ops.go）调用workspaceViews的路径。仅Runtime期望实例列表排除**由对应binding的reservation_id明确确认RELEASED/EXPIRED**的历史代次；用准确reservation关联，不靠workspace名称、最新任意reservation或时间过期猜测。
2. RESERVED（即便expires_at已过）及COMMITTED仍必须可见，保留Runtime真实观察/释放闭环；不能用过滤掩盖未知/不一致身份。不要直接改共享workspaceViews使普通用户的工作区历史消失，按Runtime专用视图处理；用户/Namespace/Home本身继续下发。
3. RecordObservations对inactive/stale/错身份仍拒绝，不能把已释放实例的观察改成accepted或取消fencing。不能删除真实binding/预留/历史观测或手改额度来消错。公共API和既有JSON字段不另造版本。
4. 随机测试库的真实Store/HTTP定向回归：同一用户有COMMITTED、RESERVED已过期时间、RELEASED、EXPIRED的准确bindings，Runtime仅排除明确终结项，公共历史不减少；运行实例观察仍正常接受、inactive观察仍拒。不要只验拼好的静态JSON。

先交最小提交及过滤语义给W3（由用户转交，不自动发消息）。W3可同步开发已有字段的代次围栏，无新字段依赖。报告docs/reports/W2-R21U.md含准确ref/命令/结果；只测本次条件，不重跑认证/存储全矩阵/额外SHA。之后原W5组合两个小ref验收，统筹再构建两个控制镜像修复当前同一已授权发布阶段，不重建Portal。
