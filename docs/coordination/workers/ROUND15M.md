# R15M：CPU进入更新准备，GPU与工具镜像接入分开收口

**原 W2、W3、W5 三份现在同步发送。无需新增 worker。** W1/W4 本轮不返工。

基线 `coordination-round15k-qa-v1`（d39658a）；CPU产品与 W5 测的543efb8一致。先读 `docs/reports/COORDINATOR-R15L-REVIEW.md`。W2保留自己的GPU增量，不把未完成GPU代码作为CPU发布前置。

| 对象 | 现在做 | 等谁、等到哪一步 |
| --- | --- | --- |
| [W2](R15M-W2-gpu-inventory.md) | 每类型库存事务、释放及精确调度契约 | 不等其它worker；先交可执行selector/type样例，再完成后端 |
| [W3](R15M-W3-template-and-cronjob.md) | 工作区可信ID env、CronJob识别/可观测性 | 这两项立即；GPU调度消费只等W2的新契约/样例，不等其全部测试 |
| [W5](R15M-W5-evidence-correction.md) | 更正GPU失败判据和报告边界，保留QA回归 | GPU库存修订复测等W2交具体代码ref；新模板接入复测等W3小修，不等全部GPU功能 |
| 统筹 | CPU控制服务更新准备、终审及后续真实生命周期 | 不等GPU；需要sudo的导入由用户终端执行；新工具镜像接入等W3可信env及目标复测 |

W5现有CPU联合5/5与容忍项结果已接受，不重复整轮认证、整包SHA或全部环境测试。新GPU试点仍关闭，第一种真实硬件是T4，3090/4090/A100只做合成类型拒绝/选择测试，不声称实卡通过。
