# R15R验收：七项已修，两项原要求尚未落实

2026-11-19（新加坡）。已读W1 b744b67、W2 406fed8、W3 c804bbc、W4 7a1d946及用户提供的W5-R15R。统筹仅做本机源码/合成PG复核，无root、集群/真实库读写、新下载、部署或用户workspace操作。

| worker | 本轮判断 |
| --- | --- |
| W1 | 下载器已入库且补续传/token刷新/OCI manifest；当前截面基础镜像12个blob共约5.16GB已齐、index存在，报告“仍2.2GB下载中”是较早截面。最终cuda-dev、wheel闭包、nvcc/torch/sm_75验证仍未交，继续原任务 |
| W2 | 原中央7个库存/旧数据/重放场景统筹复验全通过，helper真实映射目标通过。但上轮已要求的刷新原子性与admit响应冻结仍未落实，两个实际复现失败，GPU候选暂不批准 |
| W3 | GPU模板消费者4个Terraform目标、Runtime GPU/Consumer目标统筹通过；W5真实helper→Terraform证据接受其范围。代码任务关闭，无需重做；官方Coder/Jupyter与真实GPU留统筹 |
| W4 | 混卡拒绝、型号/可见显存展示及草稿保留已交；独立归档副本typecheck、目标7项统筹通过。代码任务关闭，无需重派 |
| W5 | 原7例旧失败→新通过、helper与模板及表单QA有效；只补本报告两个实际接口缺口，别重跑全部旧矩阵 |

## 两项仍未落实的要求（W2 406fed8）

1. **被拒绝的旧观测仍修改external_occupied。** `gpu_snapshot.go`先在事务外UPDATE external_occupied，再调用RefreshGPUTypeObserved判时间/推导available。中央新fixture先记录外部占用1，再提交旧一秒且外部占用0的快照，返回CONFLICT但数据库external从1变0。原R15R提示词第7项明确要求同事务，报告称“仍在类型行锁事务”与源码/实测不符。
2. **同build准入响应仍返回新目录，不是原绑定快照。** 实际HTTP InternalHandler+合成Coder+随机PG先成功admit Tesla-T4/15GiB，随后只修改目录selector和显存，再重发相同build。返回200，但gpu变成changed-model/8GiB；数据库binding仍Tesla-T4/15GiB。handleAdmit两次GetGPUType（注册前和响应处），未使用saved约束。原R15R提示词第3项已明确禁止各处读取新目录；报告中的“admit/重放不再读新目录”尚不成立。

复现：[刷新原子性](../../scripts/review/fixtures/r15r-refresh-atomic_test.go.txt)、[响应冻结](../../scripts/review/fixtures/r15r-frozen-response_test.go.txt)。日志 `target/review-r15r/two-consumers-final.log`，2失败；每轮自建r15_review_*随机回环库均finally DROP。首个fixture最初与其它测试共用进程时受gpu_types观测残留影响，已在自身setup重置所拥有合成类型，最终独立复现证明的是被拒后部分写入，不以setup错误判产品失败。

旧七项结果在 `target/review-r15r/policy-probes.log`。既有绑定已能读且Store重放字段补齐，是实际进展；剩余不是重做这些修复，而是把其结果用于真正HTTP消费者。保守全计外部allocated可能低估空闲，接受为当前边界，不因此声称精确逐卡空闲已实现。

## 验证边界与后续

W3/W5的Policy仍为合成上游，真实helper/terraform存在不等于实际Policy→helper→最终准入整链已现场通过；不把自造代理认证当官方Coder Cookie/RBAC。W3/W4暂不返工，统筹后续使用实际Policy合成栈合流，再独立进行已有Jupyter现场验收。现有CPU连接/Home不受本轮影响，GPU保持关闭，不重放旧更新包。

[R15S继续安排](../coordination/workers/ROUND15S.md)：只继续原W1/W2/W5，三份可同步发送；W5最终复验只等W2小提交，W1不依赖其它。无需新worker/当前sudo操作。

## 用户新的下载偏好

已写入AGENTS及镜像方案：后续先缓存，再中国大陆可访问可信镜像源，官方直连可用时使用直连，代理最后降级。当前任务不切源/重启/重下；尚未开始的新依赖按新规则，原总5MB/s和共享锁保留。此轮没有替换正在下载的来源，也没有做额外公网大文件下载。
