# Worker 提示词

**第四轮四方已交付并完成统筹本机集成，当前不需要重发下面的旧任务。** 现状见 [R4 验收报告](../../reports/COORDINATOR-R4.md)，定位标签 `coordination-round4-integrated-v1`；下一步与用户[验收网页](../PORTAL-PREVIEW.md)，并准备官方候选和现场验证。下面保留原派工记录。

**当前使用 [第四轮任务](ROUND4.md)，开发基线为 `coordination-round4-v1`。** 第三轮四方成果、统筹小修与失败证据已包含在该标签中；每份提示词均可完整发送给对应 worker，无需此前聊天。

| Worker | 当前提示词 |
| --- | --- |
| W1 | [接管后台队列与执行器，打通存储开通](R4-W1-storage-end-to-end.md) |
| W2 | [权限与资源账本证据链](R4-W2-lifecycle.md) |
| W3 | [主模板 gate 与确认释放](R4-W3-template-runtime.md) |
| W4 | [网页表达修订与真实接口](R4-W4-portal-review.md) |

可以同时写代码；用户可先验收已有 [fixture 界面](../PORTAL-PREVIEW.md)。最终联调由统筹先合成 W1/W2 producer 修订，再给 W3/W4 同一 ref；不能以旧基线或演示代替允许创建/停止流程。

worker 使用各自 worktree/分支；干净的旧 worktree 可从新标签切新分支，不覆盖旧成果。root、宿主机管理和集群写全部留到用户与统筹联合验收，见 [执行边界](../PRIVILEGED-OPERATIONS.md)。

[第一轮计划](../PLAN.md)、[第二轮任务](ROUND2.md)、[第三轮任务](ROUND3.md) 和旧提示词保留作历史。其旧职责、源码 bridge/UI overlay、HMAC、旧 Namespace 与旧 ref 不覆盖第四轮协议。
