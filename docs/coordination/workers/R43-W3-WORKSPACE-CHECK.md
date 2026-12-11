# 发给 W3 · 工作区启停与开发出网验收准备

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`。以中央 `67e162af2687e6d4b1942ceab8c7ce1309273746` 为对照，先读 `AGENTS.md`、`docs/reports/COORDINATOR-R42-LIVE.md`、`docs/reports/COORDINATOR-WORKSPACE-EGRESS-LIVE.md`、`docs/requirements/workspace-connectivity.md`。本任务与 W1 并行。现网活动模板为 CPU `28edbfaf-bc09-44ac-8611-8ad4d84d432d`、T4 `28c86232-05e0-49d3-89a7-5e6ac77e898f`。中央已完成新版 CPU/单卡和连接现场测试，12 个指定旧工作区处于停止或失败，下次启动自动更新。

1. 准备普通成员从门户进入 Coder 的验收操作单，覆盖新建 CPU、标准 T4、停止、再启动、删除试验工作区。逐步核对实际 CPU/RAM 配置、分配的 GPU、Coder 构建、Pod、Policy 账本、个人盘同一 PVC 与测试文件保留、NAS `/datasets` 和 `/models` 只读。选用已有镜像和最小测试文件。另备一个旧版工作区首次启动更新用例，先用隔离夹具复现，现场仅由统筹在指定测试项获授权后执行。
2. 复用 `deploy/workspace-egress/egress-probe.py` 和 `deploy/candidate-artifacts/workspace-egress-pilot/`。先跑 `python3 -m unittest discover -s deploy/workspace-egress -p 'test_*.py'` 和 `python3 deploy/candidate-artifacts/workspace-egress-pilot/test_render_egress.py`。整理两个节点上 CPU/GPU 试验 Pod 的出站候选与精确回退。目标是受管测试工作区的 HTTPS 443，用小文件 `curl`、Git 浅克隆、pip 下载测试；同时核验另一账号工作区保持隔离，私网、管理面、元数据和 NAS 保持现有边界。明确需要现场证实的选择器、实际流量和恢复证据。上一轮规则已撤销，因此结果只能作为旧试点对照。
3. 为三个 Agent 制作最小验收步骤。分别记录版本可运行、端点可达、授权测试账号能完成一次任务。401/403 只记录到达服务，超时记录为待诊断。凭据由统筹在授权会话中提供。桌面 VS Code 验收要等服务器下载完、远端窗口成功打开，并在自己的测试目录执行命令和读写文件。通过 Coder SSH 做一次小文件上传和下载。记录下载和缓存需求，复用项目中优先可信大陆源和限速 5 MB/s 的现行约定。

交付 `docs/reports/W3-R43.md` 及可重复运行的本地测试、现场操作单。列出基线、提交、命令、实际通过或待现场。工作范围限本地/隔离夹具与只读观测，真实策略 apply、账号配额、工作区启停和数据操作由统筹执行。保留现有 12 个工作区和其他活动工作区的状态。
