# R36 现场验收

2026-12-05，新加坡时间。生产门户构建来自 `d7b271d`，资源与权限代码基于 `66825ec`，宿主机权限入口修复 `bc001e9`。

## 发布

- 两台 T4 节点各一个非 root 采集器，专用 PVC 只读连接节点的 PodResources socket。两份 PVC 均为 Bound，采集器均持续发布两张卡的有效观测。旧 DaemonSet 通过调度选择器暂停，恢复时先停新采集器。
- `lab-resources`、`lab-policy`、`lab-portal-candidate` 滚动更新并就绪。生产入口返回 R36 构建，含逐卡归属、GPU 等级及 CPU 直接创建入口。
- 首次节点准备发现 ACL 命令行入口缺失，修复后复用已导入的镜像。增加了实际 CLI 回归。

## 单张物理 T4

| 检查 | 结果 |
| --- | --- |
| 实际工作负载 | `lab-t4-02`，1 vCPU、2 GiB、1 张 Tesla T4，15360 MiB |
| 卡与工作负载对应 | Pod 内 `nvidia-smi`、采集器 PodResources 和成员资源接口的 GPU UUID 一致。采集器 Pod UID 与 Kubernetes 实际 Pod 一致 |
| 单卡状态 | 利用率 0%，分配状态为已分配，GPU 等级为标准 |
| 权限 | 本人和 Lab 管理员能看到工作区名称，另一成员只看到分配状态。公开接口省略内部 Pod 原始字段 |
| 释放 | 可用额度 4→3→4。停止后卡恢复未分配，试点工作区删除 |
| 清理 | 试点模板、临时池、授权及节点池标签已处理，成员额度恢复。个人盘 READY，成员访问原 CPU 模板入口 HTTP 200 |

现场按三类真实登录验证 HTTPS 资源接口，并核对生产前端版本。前端渲染沿用隔离联验结果。当前普通成员通过 CPU 模板创建。GPU 池本轮用于单卡试点。

节点 ACL 为一次性设置。kubelet 重建 socket 后需在节点上核对并重新授权，期间逐卡归属降级为未知。

证据目录 `target/prepare-r36-pilot/live-release.json`、`target/prepare-gpu-pilot-r36/evidence/`。隔离联验见 [W5 R36](W5-R36.md)。
