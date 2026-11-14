# W4：连接服务文案与共同版 LiveApi 验收

读取 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5-JOINT.md`、统筹 R5F 报告。从 `coordination-round5-joint-review-v1` 使用独立 `worker/w4-round5-joint`，只改 Portal 与 `docs/reports/W4-R5J.md`。原状态修订和 42 项常规测试/5 项探针已经通过，不重做布局或框架。

1. 用户问“Agent 已连接”是什么意思。普通页面将它改为 **“连接服务在线”**，其他 agent 状态也用同一中文术语；简短说明它负责工作区终端/SSH/应用访问，具体工具的可用状态独立显示。保留 agent_status 协议枚举，不能把 connected 当成 JupyterLab/VS Code/PTY 已成功；演示仍明确标合成数据。
2. 对照 W2 的相同主站 origin 与 app wildcard 做链接校验：主站若配置 :8443，只允许该 origin，不顺带允许默认443；应用 wildcard 只允许其子域，不允许裸的 apps 域，并按明确端口规则处理。不要从响应 URL 自证信任。补跨前后端配置例子的必要测试，显式演示信任根不进入 live。
3. 共同基线已经有三条新 GET，不能继续以 `4c8253e` 旧运行进程的 404 当当前 producer 结果。可以先补新 LiveApi 的实际 HTTP 测试和文案，W1/W2修订合成后再对统筹给出的同一 ref 完成全链路。用真实 W1服务+Policy/隔离PG+W3 reader，你的实际 LiveApi 发请求；Kube/Coder 顶层可 HTTP 模拟，但不是手写 fetch 返回值。
4. 覆盖健康资源、来源部分故障/null、失效会话、他人404、错误cursor400、running→stopped、应用未配置/健康异常及安全交接；原 v1.1 9 项 live 回归也在同一真实新 producer 上跑。展示页面保持 fixture/live 严格区分，不回退或假成功。统筹已有 `scripts/review/r5-cross-service.py` 验证实际 LiveApi 在正常资源时会收到503，这项要等 producer 修好，而不是让前端忽略。

交普通用户可访问的回环候选预览、中文截图、精确共同 ref、测试命令/退出码和未执行项。最终需要读真实链路数据的预览也标“评审环境，Kube/Coder 上游模拟”，不能称实时集群；真实终端/IDE仍联合验收。你已有 4185 演示可以保留，root/现网/网关/集群写/部署不执行，不新增 worker/代理。
