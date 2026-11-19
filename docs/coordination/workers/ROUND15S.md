# R15S：只继续原W1、W2、W5

**三份提示词可以同步发送；W3/W4本轮代码任务已接受，先不发新任务。不需要新worker。** 先读 `docs/reports/COORDINATOR-R15R-REVIEW.md`。

| worker | 立即工作 | 依赖 |
| --- | --- | --- |
| [W1](R15S-W1-cuda-build.md) | 已下载基础镜像本地读入，完成CUDA实际构建/工具验证 | 不等任何worker；后续新下载按大陆镜像源优先、代理最后，新规则不重下本次已完成基础层 |
| [W2](R15S-W2-two-consumers.md) | 只修上轮未落实的刷新原子性与admit冻结响应 | 不等W1/W3/W4；小提交即可交W5 |
| [W5](R15S-W5-two-consumers.md) | 先复核两个目标fixture，收到W2修订即复验 | 最终两项等W2小ref；CUDA到了另报本机范围，不等其全部构建后才交W2结论 |

W3/W4交付保留，不重复Jupyter路径/型号表单/旧认证Home矩阵。统筹负责合流与现场，GPU仍关闭；当前无用户root/导入步骤。历史“所有新下载默认代理”已被新偏好覆盖，原总5,000,000 B/s限速仍保留。
