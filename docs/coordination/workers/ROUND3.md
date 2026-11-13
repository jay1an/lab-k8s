# 第三轮：固定接口，定向修订，同时开始网页

统筹已直接验收 W1/W2/W3 的第二轮成果，详见 `docs/reports/COORDINATOR-R2.md`。不重新规划架构，不重做已经通过的存储工具与独立服务；这轮集中关闭实际复现的问题。

共同仓库 `/home/jay1an/coder/development`，Git ref **`coordination-round3-v1`**，包含三方全部 R2 交付、统筹复验、公开网页契约和共享 fixture。该标签仍是开发基线，不是发布版。

唯一接口约定：`contracts/FREEZE-v1.1.md`。网页代码生成只用 `contracts/portal-public.v1.1.openapi.yaml`，不读取混有旧 bridge/HMAC 内容的候选文件。

| Worker | 这轮工作 | 提示词 |
| --- | --- | --- |
| W1 | 把现有 runner 改接统一 claim/report，并完成真实 W2 往返 | [R3-W1](R3-W1-storage-wireup.md) |
| W2 | 修复权限/绑定/模板与公开 DTO，提供一致的生产者接口 | [R3-W2](R3-W2-policy-fixes.md) |
| W3 | 停止对接旧 v1.0，消费 v1.1，闭合资源观察和释放 | [R3-W3](R3-W3-runtime-wireup.md) |
| W4 | 开发独立 Portal，先显式 fixture 预览，预留真实接口模式 | [R3-W4](R3-W4-portal.md) |

可以四方同时开始。W4 可先完成 UI/组件；只有后端修复和跨服务流程通过后才做真实联调，不用原型替代权限验收。W1/W3 的最终真实 W2 测试需以统筹随后给出的 W2 修订提交运行；接口目标已固定，不能遇到不兼容就自行退回旧 HMAC。

worker 在各自独立 worktree 从该 ref 建新分支，保留已有提交和未提交改动，不再次 cherry-pick 前两轮成果。统筹独占共用文档、公开冻结契约与最终构建接线。root 和集群写操作仍由用户与统筹联合验收。
