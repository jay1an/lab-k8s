# 原W5：拿到可运行小ref后再发的真实流程验收

**发送前置：W1/W2已能按统筹协议实际开通与手动同步回报，W3有卷绑定消费者小ref。未到此前置，本提示词先不发送，不让你重复等待/只验局部。** 原R16G报告按实际范围接受，旧局部修复不重跑。

直接读 `/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md` 与 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R16G-REVIEW.md`。统筹补测实际公开API生成revision=1，不把SQL seed的revision=0当API缺陷；task/space数据库代次已有校验，真正缺完整输入/字段/操作/状态对齐。

1. 从**实际公开API**配置空间/触发任务，真实Policy＋随机PG→W1实际Client/Runner/Executor＋临时文件/fake内核→后端report→W3实际fake Kube PV/PVC/Bound观测→空间READY。不SQL直接seed READY空间/完整task跳过缺失生产者；基础合成账号/backend/统一身份fixture可按受保护登记提供，并注明来源。
2. 一次真实手动备份→新目录恢复，含用户manifest.json/空目录；一次失败→保上次成功→可重试；自动设置/时钟调度开关、单任务/续租/重放/旧代次拒绝。sync不能改额度或因失败禁SSD，时间不靠前端猜。
3. 实际DesiredState→Controller额度/卷/绑定、真实admit→lab-policy-helper→模板/work→准入。使用真实HTTP和同协议字段，不用任意suffix fake server当整链。W4页面当前修复关闭，只按后端实际JSON验证关键状态，真实现场浏览器由统筹另安排。
4. 增量检验统筹RealMount外部命令边界、/data与专用根合法正例、系统根/UUID/逃逸拒绝；不能只用自制FakeMount多带target而忽略真实适配器丢字段。真实磁盘/卸载/NFS/内核EDQUOT不做，所有fake明确。

交`docs/reports/W5-R16H.md`：具体三方ref、实际组件入口/阶段证据、失败与未执行分别记录。随机PG finally DROP；无root/SSH/kubectl/真实库/Secret/private/用户目录/新下载/新worker/自动消息，不代修产品。
