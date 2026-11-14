# Worker 提示词

**当前派工为 [第五轮](ROUND5.md)，基线 `coordination-round5-v1`，继承已验收 R4 集成。** 用户要求中文 Portal、真实硬件/节点资源视图和原生连接入口；沿用四个 worker，不新增。统筹只负责指导、审查和验收。新功能仍待实现，原 4182 是 R4 测试环境。

| Worker | 本轮完整提示词 |
| --- | --- |
| W1 | [集群资源与逐卡遥测](R5-W1-cluster-resources.md) |
| W2 | [公开资源与本人工作区接口](R5-W2-public-api.md) |
| W3 | [固定官方 Coder 原生连接适配](R5-W3-coder-access.md) |
| W4 | [中文 Portal、看板与工作区入口](R5-W4-chinese-portal.md) |

四人可以同时开始，统一接口与文件归属见 ROUND5；共同联调由统筹给出合成 ref 后，W2 完成接线、W4 跑真实 LiveApi。root/宿主机/集群写仍留到联合验收。

下面为历史记录。第四轮四方已交付并完成统筹本机集成，见 [R4 验收报告](../../reports/COORDINATOR-R4.md)，定位标签 `coordination-round4-integrated-v1`，不重发旧任务。

**历史 [第四轮任务](ROUND4.md)，当时开发基线为 `coordination-round4-v1`。** 第三轮四方成果、统筹小修与失败证据已包含在该标签中。

| Worker | 第四轮提示词（不重发） |
| --- | --- |
| W1 | [接管后台队列与执行器，打通存储开通](R4-W1-storage-end-to-end.md) |
| W2 | [权限与资源账本证据链](R4-W2-lifecycle.md) |
| W3 | [主模板 gate 与确认释放](R4-W3-template-runtime.md) |
| W4 | [网页表达修订与真实接口](R4-W4-portal-review.md) |

可以同时写代码；用户可先验收已有 [fixture 界面](../PORTAL-PREVIEW.md)。最终联调由统筹先合成 W1/W2 producer 修订，再给 W3/W4 同一 ref；不能以旧基线或演示代替允许创建/停止流程。

worker 使用各自 worktree/分支；干净的旧 worktree 可从新标签切新分支，不覆盖旧成果。root、宿主机管理和集群写全部留到用户与统筹联合验收，见 [执行边界](../PRIVILEGED-OPERATIONS.md)。

[第一轮计划](../PLAN.md)、[第二轮任务](ROUND2.md)、[第三轮任务](ROUND3.md) 和旧提示词保留作历史。其旧职责、源码 bridge/UI overlay、HMAC、旧 Namespace 与旧 ref 不覆盖第四轮协议。
