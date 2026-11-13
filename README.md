# 实验室 Coder 工作区

最新路线：官方 Coder Community 成品 + 独立 Lab API/Policy/Runtime/Storage/Portal，见 [架构决策](docs/coordination/ADR-002-OFFICIAL-CODER.md)。三名 worker 的第二轮成果已导入 `integration/review-round2`，已有测试通过，但补充验收发现权限与接线问题，尚不能部署；见 [第二轮统筹报告](docs/reports/COORDINATOR-R2.md)。下一步按 [冻结接口](contracts/FREEZE-v1.1.md) 和 [第三轮提示词](docs/coordination/workers/ROUND3.md) 修订，W4 可同步开始独立网页预览。

本轮开发安排见 [统筹计划](docs/coordination/PLAN.md)、[共同接口与行为约定](docs/coordination/CONTRACT.md)，以及 [worker 提示词](docs/coordination/workers/README.md)。原始交接快照保留在相邻的 `snapshot-2026-11-13/`，本目录是从其定制源码建立的开发副本。

使用 Coder 在实验室 Kubernetes 集群上自助启动 CPU 或 GPU 工作区。浏览器入口提供终端、VS Code、JupyterLab、应用预览及集群资源看板。

- [当前状态和待办](docs/STATUS.md)
- [Coder 部署、模板和账号手册](deploy/coder-pilot/README.md)
- [集群看板构建和回滚](deploy/coder-pilot/cluster-dashboard/README.md)
- [控制面和高可用规划](docs/CONTROL-PLANE-PLAN.md)
- [个人卷、NFS 和硬配额](deploy/storage/README.md)
- [开发协作](CONTRIBUTING.md)

在已配置实验室内网 DNS 和 CA 信任的设备访问 [Coder](https://coder.lab.internal)。管理员可用用户名和密码建号。开通持久个人卷后，用户的工作区将同一份个人存储挂载到 `/home/<用户名>`。账号建成时自动开通个人卷尚未实现。
