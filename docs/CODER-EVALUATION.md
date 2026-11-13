# Coder 适配与接入

实验室使用 Coder 统一提供内网登录、自助创建工作区、启停、SSH、浏览器终端和 IDE。核心基于固定的 Coder v2.38.7，采用 AGPL-3.0。上游模板权限和自定义组织角色列为 Premium。当前暂缓按次审批，启用本地账号。 [上游许可证](https://github.com/coder/coder/blob/v2.38.7/LICENSE) · [模板权限](https://coder.com/docs/admin/templates/template-permissions/) · [组和角色](https://coder.com/docs/admin/users/groups-roles)

| 需求 | 实验室接入方式 |
| --- | --- |
| 计算 | Terraform 把 CPU、内存和 GPU 申请转成 Kubernetes requests 和 limits。调度器在同一节点满足资源和挂载条件，设备插件分配具体 GPU。 |
| 个人环境 | 以账号 ID 绑定持久个人卷，在每个工作区挂载到 `/home/<用户名>`。NFS 后端执行硬配额，公共数据和模型以只读方式共享。 |
| 全局资源 | 同源 Cluster API 沿用 Coder 登录，通过只读 RBAC 和节点遥测展示调度分配、实际用量、逐卡显存和文件系统容量。 |
| 连接 | 内网 HTTPS 和 WebSocket 支持浏览器终端、JupyterLab、应用预览及 VS Code。SSH 使用 Coder CLI。 |

[当前状态与待办](STATUS.md) · [部署与工作区模板](../deploy/coder-pilot/README.md) · [集群看板](../deploy/coder-pilot/cluster-dashboard/README.md)
