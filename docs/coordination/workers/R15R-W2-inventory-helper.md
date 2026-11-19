# 原W2：修库存消费者，先交CPU兼容与helper

沿用94786d5原分支。HTTP observed_at旧问题已关闭，别重写；读中央R15Q报告与 `scripts/review/fixtures/r15q-gpu-consumers_test.go.txt`，7个实际负例已用随机PG复现，不以旧绿矩阵代替。

## 优先独立小提交

1. migration0013给旧CPU行显存NULL，LatestBinding直接scan int64失败；兼容旧数据/nullable字段，不要求删绑定或重建workspace。相同GPU build重放SELECT漏gpu_type_id及冻结字段，导致原样重试CONFLICT；返回完整原revision及原约束。
2. admit JSON已有gpu，但 `cmd/lab-policy-helper` response不读/不输出。补external-provider全string map：gpu_type_id、gpu_count、gpu_node_selector_json、gpu_visible_memory_bytes、gpu_nominal_memory_bytes、gpu_whole_card、gpu_mixed_card_node；可用同语义命名但先在小提交附精确样例。CPU兼容，GPU缺/坏值明确失败，不能allow=true却丢字段。W3可按现admit样例准备，只等此小提交联调。
3. 硬件约束以持久化快照为准：admit/重放/Decision/helper响应不得各自再读新目录；冻结值与预留匹配，原样重试不随目录漂移。旧CPU迁移和helper先交，不等整个库存泵。

## 库存目标修复

4. 同型号双卡不是mixed；先检查整节点是否可精确分配，再计入total和allocated。不能先计数再continue；未知型号与T4共存也算无法精确分配。完整度/物理数量不一致要保守处理。
5. 外部allocated不能减去没有Pod的RESERVED。中央2卡=外部Pod1+平台无Pod预留1应available0，现为1。只有有可信来源证明同一Pod已计入才去重；来源无法证明时采用保守规则，别把纯账本hold当实际Pod。保持COMMITTED不重复扣与卡数而非行数。
6. 处理fresh快照里类型/节点消失、NotReady、cordon和来源失效：停止新admit，保留并正常释放已有hold。来源失败时不能永久沿用旧known=true；事务内新admit也检查有效观测时间，避免刷新goroutine失败后继续超卖。可注入时钟，未来/失效/重放条件一致。
7. 来源观测/外部占用/available更新在同一库存锁/事务；当前先写external再Refresh验证会留下拒绝请求的部分写入。旧观测或未知来源不得覆盖新数据。

交 `docs/reports/W2-R15R.md`，先报小commit供W3/W5消费，再库存修订；只本机mock/自建随机PG并清理，无真实库、现场读写/root/Secret/GPU启用，不新增worker/自动消息。
