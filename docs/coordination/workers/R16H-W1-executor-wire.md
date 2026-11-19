# 原W1：按统一协议消费真实任务，修RealMount入口

以已交7e235bc为基线，先核对原工作树/已有分支，保留其它人未跟踪QA及CUDA成品，不从落后的branch ref重做。直接读中央绝对路径：

- `/home/jay1an/coder/development/docs/reports/COORDINATOR-R16G-REVIEW.md`
- `/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`

已通过的project/owner、manifest/空目录恢复和多用户导出不返工。**本轮交实际W2任务可执行、可回报的runner，不以fake suffix HTTP通过结束。**

1. 新定点`/home/jay1an/coder/development/scripts/review/fixtures/r16g-real-mount-adapter.py.txt`：实际RealMount只需mock findmnt命令输出便复现根target被丢掉→未拒绝；修真正的适配器/执行入口，不只FakeMount。保留/data挂载与/data/lab-ssd专用根的区分、UUID与系统根排除、no-follow边界。注册/重放/resize/status/backup各入口不得失挂还操作/成功；非root临时挂载替身正负例，真实卸载不做。
2. 严格采用统筹协议：owner_id、provision/resize/sync、execution、READY/FAILED、effective_bytes/used_bytes及sync独立结果。调用executor旧方法时做显式映射；不继续读取coder_user_id或向API发送completed/quota_bytes。revision是任务配置代次，不用registry的新版本覆盖它。
3. 验证execution与本机固定backend/node/mountpoint/UUID/profile一致，统一UID/GID与filesystem-scoped project；容量MiB按协议规范值。完整执行输入由W2受保护登记提供，不从浏览器收路径/凭据，也不自行猜缺失身份。缺输入应明确失败/拒绝，不KeyError。
4. 实际任务循环接续租、丢租/改代次/重放；备份完成提交后才回报成功，sync不伪造effective容量，无NAS不可假成功。内部调用绕过继承公网代理，失败保原文件/旧备份/时间。
5. W1只回报后端目录/配额/NFS证据；新SSD卷对象由W3建/观测，不在compute安装额外K8s写凭据。W2收到后端结果后可先PROVISIONING，两阶段Ready由W2/W3完成；不要求目录Ready等同空间可挂载。
6. W2同协议小ref一到，与真实handler/进程＋随机PG领取**实际API创建**的任务，至少完成一次provision与一次手动sync/恢复及失败回报；fake内核明确。核心代码可先据已定协议写，不等下游整轮或sudo；host包保持预检默认，不安装。

交`docs/reports/W1-R16H.md`，给真实W2 ref和请求→执行→回报结果；仅本机合成，所有现场/真实用户数据/root/SSH/kubectl/新worker/自动消息禁令保持。
