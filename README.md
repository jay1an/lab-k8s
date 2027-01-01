# 实验室算力平台

学生用同一账号进入[中文门户](https://coder.lab.apple1ab.site/lab/)、[Coder](https://coder.lab.apple1ab.site/) 和 [Nextcloud](https://cloud.lab.apple1ab.site/)。平时在 CPU 工作区写代码，需要训练时提交独立的 GPU 任务。调试 CUDA 也可以直接开交互式 GPU 工作区。

[稳定版 v1.1.0](https://github.com/jay1an/lab-k8s/releases/tag/v1.1.0) · [部署清单](scripts/operations/releases/README.md) · [交接包生成方法](scripts/review/README.md#生成交接包)

| 你想做什么 | 从这里开始 |
| --- | --- |
| 建账号、授权、办理毕业并保留资料 | [用户与额度](https://coder.lab.apple1ab.site/lab/admin/users) · [管理员步骤](docs/operations/RUNBOOK.md#师生账号管理) |
| 看谁在用卡、谁在排队，核对学生月度积分 | [GPU 用量](https://coder.lab.apple1ab.site/lab/admin/gpu) · [统计口径](docs/design/GPU-CREDITS.md#管理员看用量) |
| 第一次用工作区、上传代码或跑训练 | [学生使用指南](docs/STUDENT.md) |
| 接手项目，了解哪些功能已经上线 | [当前状态](docs/STATUS.md) · [接手指南](docs/operations/HANDOVER.md) |
| 在个人电脑上开发、预览和测试 | [协作流程](CONTRIBUTING.md) · [本地验证](scripts/review/README.md) |
| 排查故障、核对备份、发布或回退 | [运维入口](scripts/operations/README.md) · [值班手册](docs/operations/RUNBOOK.md) |
| 查本次维护的验收范围和限制 | [稳定版验收与交接](docs/reports/COORDINATOR-R290-REVIEW.md) |

## 从一条请求认识系统

1. 门户通过同源 API 读取账号、可用额度和镜像目录。Keycloak 负责登录，平台按 Coder 用户 UUID 关联资源。
2. 交互式工作区由官方 Coder 和受控模板创建。独立训练由 Policy 记录申请，Runtime 按选定的单机或双机组合在 Kubernetes 创建任务，CPU 工作区可以关掉。
3. GPU 工作区和训练可以共用常规额度。管理员也能只开放限时训练，或按任务批准一次。停止或取消后，Runtime 核对实际工作负载，Policy 才归还名额。
4. 网盘“我的项目”和“训练结果”连接本人开发盘，工作区停机后仍能访问。“我的实验文件”连接独立交换盘。NAS 承载公共数据、网盘个人文档、论文归档及备份。

## 代码入口

| 组件 | 主要职责 |
| --- | --- |
| [web/lab-portal](web/lab-portal/README.md) | 学生与管理员页面、登录跳转、工作区操作、GPU 任务 |
| [services/lab-policy](services/lab-policy/README.md) | 账号、授权、额度、申请、镜像目录和数据库事务 |
| [services/lab-runtime](services/lab-runtime/README.md) | 应用期望状态、工作区准入、建盘、训练调度和资源回收 |
| [services/lab-resources](services/lab-resources/) | 计算节点、卡容量和负载观测 |
| [services/lab-storage](services/lab-storage/) | 存储执行器、核对和恢复工具 |
| [Nextcloud 扩展](deploy/platform/nextcloud/) · [论文应用](deploy/coder-candidate/r45/thesis/lab_papers/) | 网盘导航、目录选择、公共库、论文送审与归档 |
| [工作区工具](deploy/workspace-images/student-env/) · [模板组装](scripts/operations/r71/template_bundle.py) | Python 环境、`lab train` 和 Coder 模板 |
| [接口契约](contracts/) · [架构决策](docs/coordination/ADR-002-OFFICIAL-CODER.md) | 接口定义和组件边界 |

## 快速核对

在仓库根目录执行。第一条只读本地发布记录，第二条在当前客户端检查正式入口，第三条在控制节点 01 核对集群和本机任务。

```bash
python3 -IB scripts/operations/labctl.py versions
python3 -IB scripts/operations/labctl.py access
python3 -IB scripts/operations/labctl.py doctor
```

[Git 仓库](https://github.com/jay1an/lab-k8s)保存源码和操作记录。账号凭据、数据库备份、个人文件和离线镜像由管理员单独保管。历史报告中的地址、权限和发布脚本只对应当时的环境。
