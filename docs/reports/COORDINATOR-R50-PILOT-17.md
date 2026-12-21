# R50 · 真实 Coder 启动失败与现场恢复

2026-12-21。02 试点助手已安装，原助手保留，版本未全员激活。试点工作区 r44-cpu-check 在候选版本执行 Terraform apply，首次 Deployment 创建失败。官方 Coder 构建日志中 volume-claim-binding (spec.volumes[0]) 的 claim 与原试点交换盘完全一致。没有创建工作区 Pod，也未进入 Cloud 挂载测试。

- Policy runtime.go 的 VolumeClaims 只包含 Home 与可选 SSD，交换卷使用独立 Exchange 约束。Runtime static.go 已纳入该卷，但 home.go:41 和 ssd.go:58 单独重复检查。中央 scripts/review/r50/home-exchange17.sh 在 056c69d5 复现 ready 合法组合被拒一次、启用 SSD 时被拒两次。另五个拒绝用例目前被拒，修复后必须继续拒绝。
- 原验收脚本失败且无 Pod 时跳过 stop。已通过试点账号官方 API 发送 stop，回读 stopped。仍预留 1 CPU、2 GiB、1 工作区，超过 expires_at 仍未释放。现场仅剩 DAV Deployment、ReplicaSet、Pod，Runtime 日志多次记录 unattributable objects keep the namespace non-empty，objects=3。controller.go 对缺 workspace-id 的常驻对象计数，阻止了 never-created 释放。
- 确认 Cloud 无授权、原卷和策略正常后，通过临时 DAV 发布者仅移除该 Deployment，授权随即收回。控制器自动回收后 API 读回三项预留均为 0，没有手改数据库。使用相同原卷、服务、证书和凭据恢复 DAV，临时发布权限已移除。单副本健康，Cloud TLS 正常、匿名、错误凭据、跨目录分别 207、401、401、404。没有修改其他学生工作区。
- 已调整验收脚本，在启动失败时提示构建编号与卷拒绝原因，即使无 Pod 也停止本次失败构建，并核对容量。失败分支的现场操作本次手动完成，脚本变更仍待联调。待 [W3](../coordination/workers/r50-exchange-17/W3.md) 修复并验收后再更新 Runtime，直接执行 python3 -IBu scripts/operations/exchange_workspace.py --trial，不重复安装助手。须验证真实双向读写和 DAV 常驻时自动回收。
