# 原W5：原生回报通过后，再验真实状态/文件/隔离

**稍后再发**：W1/W2已能用原Client回报、W3有完整绑定证据小ref后启动，不重复局部或带诊断改包的“成功”。直接读中央绝对路径`/home/jay1an/coder/development/docs/reports/COORDINATOR-R16H-REVIEW.md`和`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`。

1. 原W5链已独立复现，保留其证据；但下一版测试改成期待**原生Client.report成功**，不要继续断言ClientError或在测试中手工补owner/双重JSON编码。backend_evidence正式类型是对象，400具体来自W2的string类型解码；owner缺失是另一必填缺口。
2. 实际API创建task→真实W1 Client/Runner/Executor→后端report后断言空间PROVISIONING、backend=true/binding=false、配置rev不变；真实Runtime读fake Kube完整对象/报告→双true/空间READY。状态机隔离单测可手工调用binding-status，整链必须用实际组件观测，不能SQL seed READY绕过。
3. 两个owner不同容量/统一身份/project/本人NFS目录，不能共享backend UID/project或公共根；同owner多workspace只一份承诺。预算初次/扩容/并发不足均拒绝且旧目标/commit/task不变；外来PV写前拒绝、错误容量/来源/实例不Ready。中央两个新fixture可直接复验。
4. 原生sync→真实临时目录备份→全新目录恢复（manifest.json/空目录保留），失败保最近成功/工作盘可用、可重试；自动调度启停/单任务/实际续租/失租不发布/重放，记录真实字段，不靠退出0或task.READY单项判通过。
5. W2真实admit/helper/Decide→模板/Runtime消费者，尤其owner/ready字段完整；W4界面仍先不返工，实际浏览器后续统筹验。所有fake内核/NFS目录替身与现场未执行区别清楚，不SSH/kubectl/root/真实库/Secret/用户目录，不自行下载/新增worker或消息任务；随机库finally DROP。

交`docs/reports/W5-R16I.md`，给三方ref和未经改包的原流程结果，失败/未实现/未执行分别记录。
