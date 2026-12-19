# R50 第七轮验收 · 普通工作区身份边界待修

2026-12-19，W3 256764e5 / 1391a7fa。暂缓产品合流。中央基线 5c9b7324，保留 W5 改动。

- Runtime 全包 Go 通过。bash scripts/review/r50/pilot.sh --lifecycle 四项通过，包含 ready 元数据更新、UID 不一致拒绝、撤权后禁止重建。bash scripts/review/r50/combine.sh 9/9。中央原基线两套检查通过。
- 更新统筹测试，工作树组合使用两个独立发布账号。服务端 dry-run 接受 webhook、两组 Role/RoleBinding、Cloud 策略、初始化 Pod 和 Deployment。交换区 PVC、初始化 Pod、DAV、控制器链及交叉身份拒绝通过。
- 将 W3 两组角色定向全新 restricted 命名空间 r50-check-4890f0966375。通过临时身份模拟及 auth can-i 检查初始化和 DAV 的分工、限定名称的修改权限与撤销，不创建工作区或测试卷。两组授权撤销后创建权限消失，命名空间已删除。现有两个工作区及 Cloud 正常，四个 home 的日备均在 30 小时内。
- 新增 TestR50PilotWorkspace 使用本地假 API 与肯定的模拟 Policy 决策，验证普通 Coder 请求应只由正常身份进入授权流程。按 W3 的现有正常工作区夹具，Coder 正例通过，两个交换区发布身份均意外进入普通工作区流程并获准，各调用 Policy 一次。此结果仅涉及候选代码，未对真实工作区发送创建请求。RBAC 的 create 权限无法依赖 resourceNames 约束，需要在准入处明确隔离。
- 复现使用 bash scripts/review/r50/pilot.sh，读取工作树已提交代码。合流前 --central 仍采用旧版接口，不用于证明新身份逻辑通过。--server-dry-run 仅由统筹执行。

[W3 修复任务](../coordination/workers/r50-exchange-08/W3.md)。正式环境未启用候选权限或交换区。
