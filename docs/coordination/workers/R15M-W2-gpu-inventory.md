# 原W2：GPU类型库存原子化与可信调度契约

你继续原工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`、原分支，从你的 `f8b4a53/1e38a99` GPU增量继续；参考中央 `coordination-round15k-qa-v1` 的已验收CPU修订，保留自己的GPU工作，不回滚中央CPU逻辑。不要重做CPU退账/身份/Home/目录页面。

先读中央 `docs/reports/COORDINATOR-R15L-REVIEW.md` 与你自己的 `docs/reports/W2-R15K.md`。W5原始报告在 `/home/jay1an/coder/development/docs/reports/W5-R15L.md`；其两次 `/requests` 201不是实际占卡复现，不能照着要求第二份待审批申请必拒。

## 现在实施

1. 明确申请/Grant为权限，实际workspace admit创建reservation才占库存。每类型库存占用与原预算/预留在同一数据库事务内更新，跨不同subject必须竞争同一类型约束；只锁subject行不足以防两个用户抢最后一张卡。AVAILABLE可采用计数或从可信容量扣除活跃reservation推导，不强制特定表结构，但不能以HTTP层先读再写作原子保证。
2. 类型未知、容量未知、库存不足、tier不匹配拒绝；预留→已使用不重复扣；同build重放不再扣；确认停止/删除/从未创建释放只加回一次；失败回滚、重试和进程重启无泄漏。运行中、LIST失败、上游失败不能提前释放。采集刷新不能覆盖活跃库存占用；若还无真实容量来源，保持真实T4关闭，如实交接。
3. 立即先交给统筹/W3一份可执行增量契约和CPU/GPU样例：逻辑type_id、产品名、标称/可见显存、可信node_selector、同型节点限制、容量known/fresh字段与拒绝语义。`gpu_models=[tesla-t4-16gb]`不能被误当真实硬件label `Tesla-T4`；明确可信映射从哪里读、如何固定到binding/Decision及如何做PodSpec校验。不要让用户自报selector授权。无同节点混卡精确设备支持就拒绝/不开放，不借普通整卡资源声明精确设备已保证。
4. 目标测试：总1卡两名有资格的独立用户并发真实admit，最多1个活跃reservation；相同intent重放；事务失败无扣减；commit无二次扣；合法释放一次且重放不加；释放后另一用户可占用；错型号/未知容量/运行中假释放拒绝。检查reservation、按类型占用、subject账本和audit，不把待审批请求行当reservation。保留CPU与现有权限回归。

## 交付与边界

现在与W3/W5同步做，不等新镜像/NAS。先交契约/样例即可启动W3调度消费，完整库存实现另报具体ref。写 `docs/reports/W2-R15M.md`，区分实现、测试、未接真实容量/硬件，不写“全链上线”。

只用自己新建并最终DROP的127.0.0.1:55432随机合成库，显式LAB_POLICY_TEST_DSN，离线Go依赖。无root/kubectl/真实库/Secret/Home/镜像导入/网关写，不读中央private或.kube，不新增agent或自动发消息。原共同下载代理/总限速约束保持，本任务无需下载。中央CPU候选不自动合你未验收的GPU增量。
