# 原W5：只补两个仍未通过的消费者

沿用自身QA分支。你的R15R七项修复、helper→Terraform、W4结果有效，统筹目标复核也过；W3/W4先不返工。只补此前R15R已经要求、报告却仍未落实的两项：

- 中央 `scripts/review/fixtures/r15r-refresh-atomic_test.go.txt`：拒绝旧source后external从1变0，事务部分写入；先复现406fed8，再等W2小ref同判据通过。自身setup要重置自有合成类型的观测，别把跨测试残留当业务失败。
- 中央 `scripts/review/fixtures/r15r-frozen-response_test.go.txt`：实际HTTP同build重发返回改过的新目录selector/8Gi，binding保留原Tesla-T4/15Gi；修后接口/helper与Decision均返回原snapshot，目录变化不误释放旧hold。不要只测RegisterBindingRevision返回revision。

使用真实Policy handler+合成Coder+随机PG，不需要真实硬件/集群；仅后续与已到helper做针对性联合。各自拥有的随机库finally DROP，Node/Go沿用已知绝对工具路径。不重跑完整认证/Home/SHA/前端全量。W2小ref到了先交两项结论，不等W1CUDA；CUDA成品到了再报普通用户静态/工具范围，真实T4仍留统筹。

交 `docs/reports/W5-R15S.md`，无root/kubectl（含只读）/真实库/Secret/private/用户Home或验收workspace，无新worker/自动消息；不自行下载。
