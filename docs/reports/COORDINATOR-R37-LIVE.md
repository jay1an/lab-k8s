# R37 T4 创建入口现场验收

2026-12-06，新加坡时间。W2/W3 合流基线 `2a17670`，W5 隔离联验通过。官方 Coder 已发布 `lab-gpu-t4`（显示名「GPU · Tesla T4」），活动版本 `fff15579-4cf3-490b-9130-e98203dfe202`。普通成员创建页与 CPU 原模板均通过读取验证。

## 现场修正

- 官方 Coder 解包时需要显式父目录。修复打包器并补回归，随后的实际预览和编译通过。
- 现网 Coder `template_rbac` 未启用。模板可列出给成员，启动时的受信 owner UUID 名单只含 `r22a` 与 `r22b`。在 Policy 预留前拒绝名单外启动，停止及删除保留原流程。Terraform 四项均通过。
- 两台 T4 节点登记至 `gpu-standard`，使用现有 `lab-nvidia-workspace` 和已缓存的 CUDA/PyTorch 镜像。T4 池要求 Basic 成员走正常审批，最长单次申请 24 小时。两名首批测试账号的基础额度均为 1 张，`r22a` 原 0 张，`r22b` 原 4 张。各自 CPU、内存、个人盘等字段按原值读回。

## 现场验收

| 项目 | 结果 |
| --- | --- |
| 真实创建 | 两账号均完成获批后台启动，均调度一张物理 T4 |
| CUDA 和 NAS | `r22a` 执行 PyTorch CUDA 小算式得 285，`/datasets` 与 `/models` 实测只读 |
| 逐卡与归属 | `r22b` 在 `lab-t4-02` 的 Pod GPU UUID 与采集及门户接口相符，空载 0% 仍显示已分配。名称仅本人和管理员可见 |
| 账本 | 首轮读取发生在预留阶段。复测等待转为正式占用后，4→3→4 通过 |
| 连接 | `r22b` 的网页终端、SSH、浏览器 VS Code 就绪，VS Code 直达 HTTP 200。JupyterLab 抽检时处于启动中 |
| 清理 | 两个临时工作区删除、测试 Grant 撤销、卡和额度释放。稳定模板与两账号各一张基础额度保留。两人 Home READY，创建页面均 HTTP 200 |

后续用户在门户「标准 GPU 池」提交 Tesla T4 申请，由管理员批准后通过 Coder 的 `lab-gpu-t4` 创建。配套报告 [W5 R37](W5-R37.md)；现场证据 `target/prepare-gpu-access-r37/evidence/`。
