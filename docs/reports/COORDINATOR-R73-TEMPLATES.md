# R73 工作区资源监控验收

2026-12-24，使用专用验收账号在未激活的版本创建临时工作区。和 R71 相比只更换 `scripts/workspace-monitor.py` 及平台临时工具目录中的启动命令，保留原有环境、挂载、权限和资源参数。

| 环境 | Coder 模板版本 | 单次启动样本 | 验收结果 |
| --- | --- | --- | --- |
| CPU，JupyterLab 和 VS Code | `aa0f6561-9ab4-4b77-833e-0ef3b5916d00` | 25.43 秒 | 内核执行、终端和资源采集通过 |
| CPU，VS Code | 同一 CPU 版本 | 25.16 秒 | 终端和资源采集通过 |
| GPU，PyTorch | `0e453bc9-9a85-4fd5-9dc1-f17fc11fd76b` | 25.08 秒 | 内核执行、终端和资源采集通过，1 张 T4 完成张量计算 |

三次成功样本都在 lab-t4-02。工作区创建到启动脚本结束的耗时不代表全平台性能。VS Code 首次验收曾在返回结果前关闭终端连接，保留失败记录，清理临时工作区后分开执行终端与内核检查，重测通过。三次成功样本使用同一批候选模板。

## 测试范围

- 在两种含 Jupyter 的环境内启动真实 ipykernel，分别执行 `!workspace-status` 和 `!workspace-stauts`。检查只输出一份文本，包含 CPU、内存、个人盘、GPU 和进程。确认无控制字符和异常，内核回到空闲。未在学生的 Notebook 里执行。
- 三种环境均通过 Coder 的网页终端连接运行命令。检查交互模式按 `q` 退出、单次文本模式、元数据 JSON，核对 CPU、内存、个人盘采集和显卡分配。核对 Python 环境、实验文件与任务命令。没有提交训练任务。
- 临时工作区均已停止并删除。验收账号占用、预留归零，临时 GPU 审批撤销，恢复原配额。
- 本地 19 项测试覆盖模拟终端、管道、光标限制、进程用量和设备采样。旧 R32H 测试主动清空 PATH 时仍找不到命令，按真实 Agent 继承路径的 4 项检查通过。见[原检查结论](COORDINATOR-R32H-READY.md)。

## 正式发布

在 01 核对两份归档、试点回执、额度和数据卷后，先将环境目录切到 `workspace-images-10ccaacee2c5`，保留 R71 和 R73。登记三种环境，激活两份 R73 模板。发布过程中两个在用工作区的实例标识和重启次数均未变化。首次紧接着重跑验收遇到登录限流 HTTP 429，未修改限流。稍后独立执行目录、账号和后端核验，全部通过。

报告问题的运行中工作区仅更新了 `/tmp/coder-bin` 下的平台命令，未重启或写入个人盘。复测两种拼写、模拟 Notebook 终端、交互退出和 JSON 均通过。此调整随实例销毁而消失。下次方便时在门户保存进度并停止旧工作区，选择[更新并启动](../../web/lab-portal/src/components/WorkspaceAction.tsx)，即可在重建后沿用新版命令。

## 维护

模板按[已提交的工具代码](../../deploy/workspace-observability-r31/workspace-monitor.py)和 R71 归档重新生成，摘要与输入固定在[构建工具](../../scripts/operations/r73/status_templates.py)。私有验收记录留在控制机 `target/r73/templates/`。可在 01 运行以下只读核对。

```bash
python3 -IBu scripts/operations/r73/status_templates.py verify
python3 -IBu scripts/operations/r71/catalog_release.py --series r73 verify
```

发布按 `check`、`prepare`、`release`、`verify` 顺序执行。双版本配置保留上一对模板。若需要回切，在确认没有其他发布后使用同一命令的 `rollback` 操作。不要强制重建存量工作区。
