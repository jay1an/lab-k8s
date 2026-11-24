# R21G：R21F验收复核与节点恢复

2026-11-24，新加坡时间。已读W1 2c1b9eb、W2 e50be87/ecfaad7、W3 66fb5e0/2880dc9/80ce100、W4 26501d5/e572f4d与中央W5-R21F。按本机范围接受W5通过项，不重跑旧矩阵；整体仍未通过，未合流/部署产品。

## 现场只读结果

- 三节点全部Ready且compute已解除cordon；metrics-server在t4-01恢复1/1。
- 原workspace已调度t4-01，但ContainerCreating；事件为旧Home NFS挂载110秒超时。
- control `/data`正常挂载；nfs-server failed、2049无监听，mountd inactive。日志明确`unable to bind AF_INET TCP socket: errno 99 (Cannot assign requested address)`；配置绑定10.0.0.179，目前该地址已存在。应先在用户终端重启现有nfs-server，再由统筹核对挂载，不重建Home/删除PVC。
- 新Longhorn未部署；不把工作区恢复与R21新后端验收混为一项。

## 必须修复的组合断点

1. W5确认backup claim路由404：W3每轮调用`/internal/v1/storage/home/backups/claim`，W2实际路由不存在。修真实接口及fencing，不能只给消费者fake 200。
2. W5确认初始化无producer：W3要求`home.initialized=true`，Policy不提供且产品无实际初始化步骤。W3执行受控初始化/观察并形成证据，W2接收持久化；不能手填true或去掉门冒充完成。
3. W5确认自动RecurringJob未实现；W2需给设置读取/desired，W3实际投影、关联卷、停用计划并观察备份结果。
4. 中央另确认前端DTO不一致：W2返回`active`及`backup_id`，W4直接读取`active_task`及`task_id`，LiveApi无转换。活动任务无法触发正确轮询/禁用，需真实producer JSON测试。
5. 中央另确认W3备份成功回报`source_snapshot_at:null`，而W2 snapshot模式强制要求该时间；缺完成时间时W3用`time.Now()`代替观察亦不成立。需真实Snapshot时间、Backup完成证据及CSI volumeHandle，按所选版本schema接线。
6. W2报告/handoff声称target_configured/target_state，但当前HomeBackupSettings实际没有这些字段；需落实可配置/可观测的target状态。identity注册ON CONFLICT可覆盖UID/GID/短名，也与稳定身份约定冲突，重复相同值幂等、不同值应409。
7. W1清单13行已修，镜像仍未下。已有`deploy/workspace-images/cuda/fetch-oci.py`提供curl限速/锁/OCI参考，不必以无skopeo/crane等待新批准；不能原样运行其硬编码CUDA/默认代理配置。

## 派工

原W1–W4同时发R21G；W1下载及schema先行，W2先补实际接口小提交，W3先初始化再接W2/W1，W4直接按现有W2 DTO修。不新增worker。W5等可运行组合后验真实producer/consumer，不只各自fake单测。见`docs/coordination/workers/ROUND21G-CLOSE-LOOPS.md`。

保留原计算SSD/临时NAS位置、快速功能测试、无额外SHA/回退包约束。本文未运行sudo、重启服务、修改集群或用户数据。
