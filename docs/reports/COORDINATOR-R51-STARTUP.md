# R51 工作区启动优化 · 2026-12-21

## 验收结果

在 R44 CPU 验收工作区上普通启动。按 Coder 构建创建到最后一个 Agent 启动脚本完成的时间计，已确认 Agent 连接，未计浏览器请求前后的渲染时间。镜像已有本地缓存。未操作 r22a、r22b 的工作区，未占用 GPU。

| UTC | 场景 | 秒 |
| --- | --- | ---: |
| 02:09:49 | 同一 CPU 工作区原版 | 69.90 |
| 02:19:42 | 关闭联网检查，人工触发存储检查 | 18.41 |
| 02:23:06 | 自动触发，原 30 秒扫描 | 18.87 |
| 02:23:34 | 随即重启 | 72.71 |
| 02:27:16 | 4 秒扫描，普通启动 | 20.18 |
| 02:27:44 | 随即重启 | 20.92 |
| 02:28:52 | 4 秒扫描，冷启动 | 19.00 |
| 02:29:20 | 随即重启，遇到卸载 | 58.25 |
| 02:31:53 | 最终 2 秒扫描，冷启动 | 20.29 |
| 02:32:20 | 密集启停，Longhorn 两分钟退避 | 152.62 |
| 02:35:06 | 复用尚未关闭的共享服务 | 11.00 |
| 02:35:25 | 随即重启 | 10.43 |
| 05:38:58 | 空闲三小时后冷启动 | 21.45 |

最终两次冷启动均小于 30 秒。不能保证频繁启停也达标。02:32 的准入只等了 2.09 秒，apply 用了 146.28 秒。Longhorn manager 02:32:44 记录了 2m0s backoff。该版本按 CSI 需求启停共享服务，重复创建有退避，见 [Longhorn v1.13.0 控制器](https://github.com/longhorn/longhorn-manager/blob/v1.13.0/controller/share_manager_controller.go#L843-L850)。没有改存储票据、延长用户数据挂载或强制卸载。若出现退避，让当前构建继续等待，避免重复取消重建。

每次验收均检查 Cloud 与 /exchange 双向随机文件读写、摘要与清理。最后 Pod 消失，预留和用量归零。r22a 工作区仍运行，重启数为零。三卷备份新鲜度通过。

## 现场部署与维护

- Coder Deployment 使用 CHECKPOINT_DISABLE=1，关闭 Terraform 的版本联网查询，保留离线镜像和提供程序来源约束。现场 terraform version 从 3.02 秒变为 0.01 秒。
- lab-runtime 主循环从 30 秒调整为 2 秒。两次完整观测和服务端释放检查保留。实测约 69–91 mCPU，21 MiB，三小时内未见 reconcile 错误。规模扩大时关注 API 负载。配置变更后检查 lab-runtime-system 中的 lab-runtime Lease 是否已由新 Pod 接管。
- lab-home-wake 在 02 复用已缓存的 Cloud 镜像，仅运行 Python 标准库脚本。仅在存在 CSI 挂载请求、共享服务已停止时增加时间戳注解，促使 Longhorn 重新检查。未运行 Cloud 应用，无用户卷。独立服务账号限制为三块 Home 卷对应的 Longhorn VolumeAttachment 按名 list/watch 与 ShareManager 按名 get/patch。RBAC patch 权限以对象为界，脚本只写注解。已验证无法读 Secrets、改挂载请求或改无关共享服务。网络只允许访问 Kubernetes API。02 缓存清理前须保留镜像。服务停止时回到原有存储调度。
- 01 仓库根目录执行 `python3 -IB scripts/operations/home-wake/deploy.py | kubectl apply -f -`，检查 lab-home-wake 命名空间 Deployment 和日志。三个账号为 r22a、r22b、r44qaabf396。新增用户或重建 PVC 后核对绑定并重新生成权限。
- 在 01 执行 `python3 -IBu scripts/operations/workspace_latency.py --measure` 仅启动、验证并停止 R44。需要复现快速重启时使用 --rapid。避免短时间反复运行。检查 `kubectl -n longhorn-system logs -l app=longhorn-manager -c longhorn-manager --since=10m --tail=-1` 对应卷的退避记录。
- 回滚可先将 lab-home-wake Deployment 缩至 0，再按需将 lab-runtime --interval 恢复为 30s，并在无构建时执行 `kubectl -n lab-coder-official set env deployment/coder CHECKPOINT_DISABLE-`。后两项会重载对应服务。无需改动卷内容和工作区模板。
