# 原W2：收口GPU准入再校验与真实可消费约束

继续原工作树/分支 `worker/w2-round6-auth-evidence`，当前实现180e8bc、报告055e26a/76708ab。统筹已独立把W5真实HTTP并发准入反例跑在新修订上：200/409，reservation=1、available=0；你的两个库存目标测试也过。**不要重做已经修复的最后一卡竞争。** CPU后端已独立上线，本任务不能回滚或重做CPU/Home/身份。

## 已复现缺口，优先修

`Store.Admit`锁定gpu_types行时只读available/capacity_known/schedulable。先给成员合法合成Home/预算/同type Grant，再把该type分别改为whole_card=false、tier=premium（原standard pool）、mixed_card_node=true，实际Admit均仍Allow并产生reservation。

最小QA位于中央非私有 `/home/jay1an/coder/development/target/review-r15m-gpu/services/lab-policy/internal/store/coordinator_r15m_gpu_constraints_test.go`，结果 `target/review-r15m-gpu/admit-constraints.log`。每个子例先恢复type初始字段，再仅改一个条件；原fixture `seedPools`会把available重置100，勿把total降为4导致下个fixture先SQL失败。

1. 在同一库存事务内读取并再次校验整卡能力、pool/tier、已验证的同型节点约束及容量。申请/审批的旧检查不能替代实际占卡校验；混卡尚无精确设备支持就不开放。拒绝后reservation/库存/ledger不得有副作用。保留成功、重放、释放一次与并发目标。
2. 补必要目标：预算/后续SQL失败回滚不扣库存；commit不重复扣；可信终止释放及重放只回补一次；未知/失效容量不把占用归零。当前只有ReleaseReservation的store层证明，不等于所有HTTP证据路径均独立通过。

## 让W3真正能消费，先交契约再完整实现

3. 当前报告让W3“读取gpu_types.node_selector”，但provisioner/runtime不能直连数据库，也不能拿普通用户Cookie调用公开目录。交一条**实际内部响应**路径，让admit/helper与runtime Decision拿到同一type_id、可信selector、显存约束、整卡数、同型限制；CPU保持兼容。把逻辑tesla-t4-16gb与真实Tesla-T4 label分开，绑定/决策固定可信约束或目录修订，用户输入不授权。先交schema+可执行样例，W3不用等全部测试。
4. 契约声称nominal_memory_bytes/visible_memory_bytes，但现model/store并不返回这两列；让真实JSON与契约一致，显示显存不得写成已测实际数。合成型号与真实目录区分。
5. 补最小可信容量刷新入口/接线：从已配置Resources reader或明确受控输入读取同型节点Ready/整卡容量与占用、时间/修订。刷新与活跃hold协调，不能定时把available重置total，也不能把管理内COMMITTED与Kube同一实例重复扣。其它工作负载占用、未知/过期/节点不可用保守处理；无真实来源就保持known=false并准确交接，禁止SQL写4冒充接入。

6. 一次性bootstrap在真实服务重启时把现有管理员username改为bootstrap-admin，统筹已通过退役部署中的一次性bootstrap env和正常管理员/me恢复处理。若改BootstrapAdmin，请只补“现有subject不覆盖profile”的小回归，不重做身份实验，不恢复线上bootstrap。

只用随机回环PG/合成外部API，离线Go依赖。交 `docs/reports/W2-R15N.md`，分别列已过、未接现场容量与调度；无root/kubectl/真实库/Secret/导入/网关写，不读中央private，不自动消息或新增worker。
