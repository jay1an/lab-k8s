# R32H：W5 报告复核与模板发布准备

2026-12-02，新加坡时间。产品冻结仍为 `c9ec61c0f66514e2df8332e43285c04285b06d14`，没有为本次复核修改产品代码。

## W5 结果与统筹判定

W5 原报告 `W5-R32H.md`、原 QA `scripts/review/w5-r32h-install.py` 原样保留：中央 10 项通过，实际安装检查为 6 通过/1 失败。失败是将 PATH 显式重置为系统默认后执行非登录 `sh`，找不到临时 bin。该负例结果本身正确。

但“模板没有为非登录 Agent 环境注入 bin”的归因不成立：实际 Pod command 在 `coder_agent.workspace.init_script` 前已有 `export PATH="/tmp/coder-bin:$PATH"`；R32 早先现场也已读到 Agent 初始 PATH 包含此目录，原缺口是 login shell 再次重设 PATH。

统筹新增 `scripts/review/r32h-agent-environment.py`，从真实模板取前置 PATH、实际 ensure-dev、Terraform 渲染的完整工具安装脚本和实际 metadata 命令，在合成 Home 执行 Agent 环境继承替身：

1. 模板在 Agent 前设置工具 PATH：通过。
2. 非登录 shell 继承该环境后发现实际生成的命令：通过。
3. 原样 `workspace-status --format json` 输出 schema 1、无 ANSI/进程表：通过。
4. 故意省略前置启动环境的 W5 负对照仍找不到命令：通过。

**4 passed / 0 failed**，证据 `target/review-r32h-agent-environment/review.json`。此为启动链环境继承试验，没有启动官方 Agent；不将 W5 原 6/1 改写为 7/0，也不修改其原报告。结合模板源码和此前实际 Agent PATH 证据，统筹判定该项不构成本候选阻断，不给 W3 重复派工，也不重开一轮 W5。

## 现场只读预检

- 三节点 Ready；用户 B Pod UID `5e56f3ae-ab99-42df-adcf-f699c86158c2` 仍 Running。
- 只读执行 `python3 -B` 导入 curses/_curses，当前镜像实际 Python 3.13.5、`/opt/jupyterlab/bin/python3`、ncurses 6.5 可用；不写 pycache、profile、Home 或安装工具到该 Pod。
- 发布器默认 inspect 通过：24 PVC、1 个运行/待运行工作区；未修改现场。

## 发布范围

新增操作入口 `deploy/coder-candidate/home-pilot-r22/operator/workspace_template_r32.py`，从冻结 Git ref 归档模板，以原模板 68050cc3 和当前 active 69d92772 为前提创建新版本；所有模板变量原样沿用，参数仍 cpu/memory/environment/host/gpu_count。只改模板源码，不构建或导入镜像，不更新控制服务。

发布前后核对全部 PVC UID/spec、ResourceQuota 和现有活动 workspace Pod UID/image/resources。先导入不激活的新版本，成功后再激活；已有工作区不重建。当前本报告记录准备状态，实际 import/activation 另记现场结果。

本地提交 W5 原交付和本轮 QA/操作入口，不推远端。Tailscale 仍只是校外可选接入方案，未安装、未配置凭据或开放公网。
