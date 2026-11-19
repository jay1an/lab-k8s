# 原W2：只收口两处实际消费者

沿用406fed8原分支。上轮七项中央fixture与helper映射已经通过，关闭旧修复，不重写库存/旧CPU兼容。报告两项声明仍与实际实现不符，读中央R15R报告。

1. `scripts/review/fixtures/r15r-refresh-atomic_test.go.txt`：第一次external=1，旧一秒快照external=0返回CONFLICT，库却变0。`gpu_snapshot.go`的外部UPDATE仍在Refresh事务外。把source时序/重放校验、external、available及revision放在同一类型锁/事务；拒绝必须无部分写入，成功一次提交。并发admit仍正确，不用新开旁路写。相同观测若包含不同占用输入也须有明确幂等/冲突语义。
2. `scripts/review/fixtures/r15r-frozen-response_test.go.txt`：真正HTTP第一次Tesla-T4/15GiB，目录改变后同build重发返回changed-model/8GiB，而binding仍原值。handleAdmit在注册前和返回处仍GetGPUType；回复必须来自已保存的binding快照。先识别同build已存在可信绑定/预留，复用原snapshot，不因目录后续变化重算或把已有hold退掉；新build按新授权处理。目录缺失/变非整卡也不能误释放原活跃实例。
3. 以实际HTTP/admit/helper/Decision证明相同build的type/count/selector/memory/whole/mixed一致；Store原样重放通过不替代响应字段校验。只用自身合成Coder/随机PG，保留CPU行为。

交小commit及 `docs/reports/W2-R15S.md` 给W5，不等CUDA。无真实库/集群/root/Secret/下载/上线，不新增worker或自动消息。完成后报告精确到实际消费者，不以尚未改的事务/快照行为宣称通过。
