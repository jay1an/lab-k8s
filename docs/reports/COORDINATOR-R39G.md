# R39G · 多卡候选验收交接

2026-12-07。验收版本 `6af306e87f555ee163624371d1467511781cbea2`，合入 W2 `b60d353`、W4 `3cc25dd` 及对应报告。统筹在合流时对齐正式接口。缺失或为 `null` 的 `allocated.gpu_cards` 视为未知，集群聚合容量不提升未知单节点的多卡上限。环境列表和详情对已核实的旧 `lab-gpu-t4` 登记提供单卡上限。`max_gpu_cards: 0` 禁用创建。模拟四卡模板仍需明确登记容量。

- 隔离 Policy 定向测试 21 项及子用例通过，包含两节点各余一张、容量字段缺失、`null`、过期、旧模板列表和详情、四张申请部分批准三张，以及 2+1 占用与回收。
- 门户 15 项定向测试与正式构建通过，构建来源已核对。W3 双卡模板离线测试 4 项通过，覆盖同一 Pod 申请双卡、拒绝三卡与旧工作区停止路径。构建和测试使用现有缓存。
- W5 的 `eed7b42` 报告保存了两次官方 Coder 合成工作负载作业。两条最新构建均为 `stop`、作业 `succeeded`、工作区 `stopped`。现场仍运行单卡版本。

证据 `target/review-r39-coordinator/r39g-{policy,portal,portal-build,template}.log`。W5 的工作区结果见同目录 `w5-r39-coder-workspaces.json`，本阶段说明见 [W5 报告](W5-R39.md)。

## 仅发 W5 · 最终隔离验收

沿用原验收工作树，固定 `6af306e87f555ee163624371d1467511781cbea2`。复用上一轮独立 PostgreSQL、Policy 和 Coder 2.38.7 环境。上轮已核对合成工作负载启停，本轮补两条接线。第一条用实际 Policy 的 `/gpu-types` 和 `/environments` 响应驱动门户，验证旧单卡、明确零卡、未知单节点容量、两节点各一张、显式两卡模板上限和模拟单节点四卡。第二条用 W3 的 `deploy/candidate-artifacts/r39-gpu-access` 双卡模板接上官方 Coder 和隔离 Policy，验证获批三张后生成两个工作区 2+1 的请求，停止后账本归零。用隔离的 Kubernetes 目标或合成接口检查工作负载规格，明确标注来源。提交 `docs/reports/W5-R39.md`，附 ref、实际 API 结果、Coder 作业与余额证据。若缺隔离运行依赖，记录精确步骤和阻塞信息。实际 T4 调度和部署留给现场验收。
