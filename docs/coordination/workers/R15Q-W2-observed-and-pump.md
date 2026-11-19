# 原W2：HTTP观测时间小修与未完接线

继续原worktree/分支，当前f27b74f/1c30d50。上轮多卡计数/缩容释放已由W5复验通过，关闭旧两bug，不重写它们。读中央 `docs/reports/COORDINATOR-R15P-REVIEW.md`。

## 立即修实际HTTP消费者

中央 `scripts/review/fixtures/r15p-observed-http_test.go.txt` 是真实InternalHandler→随机PG。第一次提交05:12:03却存05:12:05；再提交旧一分钟仍200，应409。handleRefreshGPUType读body.ObservedAt却调用Store(...,s.now())，所以Store倒退测试绿不代表HTTP已实现。

1. 区分source observed_at与receive/updated时间，持久化并比较真正观测时间。年龄/未来检查使用一致可注入时钟；HTTP过期/未来/倒退/相同修订重放和正常更新各有目标反例。fixture自身server clock与墙钟一致，不通过改期望消绿。
2. 先交此小commit/实际请求响应样例，不等大泵完工。

## 完成原R15P明确未完成的部分

3. 接已配置Resources.Snapshot最小刷新循环，source超时/过期/节点不就绪后新GPU占用失效，CPU保持服务。中央真实公开截面样例只作fake-clock，不把4卡写死或用fixture作运行输入。外部K8s占用实际传入external_occupied，COMMITTED与对应Pod不双计数，不把utilization=0当free。
4. 活跃binding硬件selector/显存约束不能随目录漂移。选简单可验证的快照或活跃期禁止变更策略，测试目录变化后已有实例不会静默换型；缺元数据不allow=true/gpu=null。
5. f27b74f已交Decision gpu_type_id/gpu_count/gpu_node_selector/gpu_visible_memory_bytes/gpu_whole_card，W3可以开始，不再相互等整批。把真实HTTP envelope和admit对应字段、helper字符串映射所需样例明确给出；CPU字段兼容。源约束一致，不要求W3读DB或拿用户Cookie查目录。
6. 原W4恢复型号表单；给**公开**GET /gpu-types、POST /requests、管理员approve和Grant的实际JSON小样例：创建body的gpu:{type_id,count}；Request响应spec.gpu_type_id；公开Grant响应spec.max_spec.gpu_type_id（不是Request的相同层级）。不等GPU库存泵/现场才交；字段已支持的不要重造。

交 `docs/reports/W2-R15Q.md`，HTTP小修/实源泵/约束冻结分别标完成，不把剩余全部归为永久边界。新功能仍仅合成PG/外部mock，不连集群/真实库/Secret或启GPU，无root/导入/网关/个人Home操作，不新增worker或自动消息。
