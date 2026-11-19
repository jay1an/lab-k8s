# R15Q：明确收口，避免交接等待代替实现

**复用原W1/W2/W3/W4/W5五人，五份提示词可以同步发送；不新增worker。** W4恢复具体GPU型号表单任务，保留旧环境管理交付，不重写页面。统筹未自动创建/消息任何任务。

读中央 `docs/reports/COORDINATOR-R15P-REVIEW.md`。CPU基线仍 `coordination-round15n-cpu-connections-v1` / fea9087，后续b0be0ae只补驱动事实；本轮未合GPU/Jupyter缺陷，不当作部署通过。保留用户验收workspace，不现场操作。

| worker | 立即交的独立部分 | 不用等什么 / 真正前置 |
| --- | --- | --- |
| [W1](R15Q-W1-executable-images.md) | 单镜像交接/入口说明修订；继续真实CUDA候选构建 | 不等其它worker；驱动已具备，不再等确认；实际T4运行留统筹 |
| [W2](R15Q-W2-observed-and-pump.md) | HTTP观测时间修复；实源刷新/冻结约束；公共请求样例 | 不等W3/W4；字段样例小提交先交即可 |
| [W3](R15Q-W3-jupyter-consumers.md) | 优先修Jupyter健康检查与真实代理路径；固定cpu-dev profile | Jupyter不等GPU/新OCI导入；cpu-dev ref早已到，不再等W1整个构建；GPU可按已有f27b74f字段实现，最终冻结约束等W2小契约 |
| [W4](R15Q-W4-gpu-form.md) | 型号/显存/整卡申请与审批展示 | 目录/spec.gpu_type_id已交，立即；最终JSON以W2小样例核对，不等库存泵或GPU现场 |
| [W5](R15Q-W5-targeted.md) | 准备新两漏检及完整Jupyter代理小用例 | 按对应小commit分别复测；不要求全员任务完成再交结论 |

优先交Jupyter小修后，统筹可使用已缓存镜像做现场候选，无需等CUDA或GPU开放。修订过再统一准备必要导入；当前不让用户先导尚未验收的包。不重跑旧认证/Home/完整大SHA/无变化镜像版本矩阵。
