# 实验室 Coder 工作区

最新路线：官方 Coder Community 成品 + 独立 Lab API/Policy/Runtime/Storage/Portal，见 [架构决策](docs/coordination/ADR-002-OFFICIAL-CODER.md)。四名 worker 的第三轮成果已导入 `integration/review-round3`，上轮关键回归关闭，Portal 可供[界面预览](docs/coordination/PORTAL-PREVIEW.md)；存储队列、模板与账本仍未通过全流程，尚不能部署，见 [第三轮统筹报告](docs/reports/COORDINATOR-R3.md)。当前修订使用 [第四轮任务](docs/coordination/workers/ROUND4.md)，公开 Portal v1.1 保持不变。

本轮开发安排见 [统筹计划](docs/coordination/PLAN.md)、[共同接口与行为约定](docs/coordination/CONTRACT.md)，以及 [worker 提示词](docs/coordination/workers/README.md)。原始交接快照保留在相邻的 `snapshot-2026-11-13/`，本目录是从其定制源码建立的开发副本。

使用 Coder 在实验室 Kubernetes 集群上自助启动 CPU 或 GPU 工作区。浏览器入口提供终端、VS Code、JupyterLab、应用预览及集群资源看板。

- [当前状态和待办](docs/STATUS.md)
- [Coder 部署、模板和账号手册](deploy/coder-pilot/README.md)
- [集群看板构建和回滚](deploy/coder-pilot/cluster-dashboard/README.md)
- [控制面和高可用规划](docs/CONTROL-PLANE-PLAN.md)
- [个人卷、NFS 和硬配额](deploy/storage/README.md)
- [开发协作](CONTRIBUTING.md)

在已配置实验室内网 DNS 和 CA 信任的设备访问 [Coder](https://coder.lab.internal)。管理员可用用户名和密码建号。开通持久个人卷后，用户的工作区将同一份个人存储挂载到 `/home/<用户名>`。账号建成时自动开通个人卷尚未实现。
