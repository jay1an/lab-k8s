# Worker 提示词

**当前使用 [第三轮任务](ROUND3.md)，开发基线为 `coordination-round3-v1`。** 第二轮三方成果和统筹复验已包含在该标签中；每份提示词均可完整发送给对应 worker，无需此前聊天。

| Worker | 当前提示词 |
| --- | --- |
| W1 | [存储 runner 接真实任务接口](R3-W1-storage-wireup.md) |
| W2 | [权限、绑定、模板与公开接口修复](R3-W2-policy-fixes.md) |
| W3 | [v1.1 执行与可恢复资源观察](R3-W3-runtime-wireup.md) |
| W4 | [独立 Lab Portal 网页](R3-W4-portal.md) |

可以同时开始；W4 先做明确标注的 fixture 界面。真实联调等待后端修复通过，不能以演示代替权限验收。W1/W3 最终往返需使用统筹提供的 W2 修订提交。

worker 使用各自 worktree/分支；干净的旧 worktree 可从新标签切新分支，不覆盖旧成果。root、宿主机管理和集群写全部留到用户与统筹联合验收，见 [执行边界](../PRIVILEGED-OPERATIONS.md)。

[第一轮计划](../PLAN.md)、[第二轮任务](ROUND2.md) 和旧提示词保留作历史。其源码 bridge/UI overlay、HMAC、旧 Namespace 与旧 ref 不覆盖第三轮协议。
