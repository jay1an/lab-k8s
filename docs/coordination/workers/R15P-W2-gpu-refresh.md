# 原W2：修容量刷新两项真实失败，交付实际调度数据

继续原worktree/分支，当前产品d830202，报告20ab52e。你的整卡/tier/混卡准入再验证和W5事务目标已通过；不要重复修旧f8b4a53最后一卡问题。CPU已真实上线，本任务GPU仍留独立分支。

## 先修已复现问题

中央fixture `scripts/review/fixtures/r15n-refresh-boundaries_test.go.txt`（复制到你自有临时Policy源码store测试包运行），原始 `target/review-r15n-gpu/refresh-boundaries.log`。只用合成库：

1. 合法一份reservation占2卡，物理total=4，刷新后返回available=3，正确应为2。当前Refresh用count(*)数单，不是SUM实际GPU卡数。
2. 合法占用1卡后容量降到0，正常ReleaseReservation因available+1超过total的CHECK而失败，连用户ledger也不能归还。容量变化/失联不能让已确认终止的实例永远无法释放。也不能仅LEAST(total,available+count)掩盖仍有其它活跃hold的情况；按真实剩余占用推导。
3. Refresh现在先无锁读占用，再UPDATE类型行，可能与Admit/Release交错覆盖刚扣掉的hold。统一事务/类型锁顺序，再汇总实际卡数，保证刷新与占用/释放互斥；给握手并发测试，不靠固定sleep。
4. 持久化真正observed_at/快照修订，拒绝倒退，过期失效；不要用每次admit都会更新的updated_at当库存观测时间。新旧请求在接收时各自“10分钟以内”不能证明顺序和之后一直新鲜。

## 接实际来源与W3消费者

5. 使用已配置 `internal/resources.Client.Snapshot` 的真实契约接最小刷新循环，不让worker连现场。中央 `docs/coordination/evidence/R15N/resources-snapshot.sample.json` 是已验证公开资源接口的过去截面，仅用于mock/fake-clock，禁止把它当实时授权或把total写死4。只计就绪可调度计算节点，GPU列表完整、型号/显存一致，库存与allocation源均新鲜；利用率0不能当空闲。
6. 总量/外部Pod占用/本平台RESERVED与COMMITTED区分，别把同一个已观察Pod算两遍，也不能忽略平台外K8s GPU占用。上游超时/失效保持unknown，CPU服务继续可用。先默认关闭或显式配置，现场启用由统筹完成。
7. **先交可执行契约与样例**：现admit成功已带gpu对象，但Runtime Decision仍只带逻辑gpu_models，实际Pod selector是Tesla-T4，W3尚无完整消费者输入。让admit/helper与Runtime Decision获得一致的type_id、整卡count、可信node_selector、实际/标称显存约束；CPU旧客户端保持兼容。明确活跃binding的硬件约束不会随目录漂移（快照或活跃期不可变策略），缺失时拒绝，不Allow=true/gpu=null。给实际端点样例，不要求W3读表或用用户Cookie读公开目录。

目标检查：上述两失败转绿；2卡/多reservation混合计数；刷新交错admit/stop的最终hold/ledger精确；容量缩减/unknown释放及重放；旧/过期快照拒绝；资源外部占用、双计数保护；实际内部Decision与admit同型、错selector拒绝。只跑变化相关及必要CPU回归。

交 `docs/reports/W2-R15P.md`，schema/样例可先交，不等全实现才让W3开始。真实T4仍不开，无root/kubectl/真实库/Secret/Home/导入/网关写，不新worker或自动消息。阶段性没接完写未完成，不用测试fixture替代现场库存。
