# R22G 接受主链修复，发布前拦截默认时钟崩溃

2026-11-26。已读 W3 `fef181e`/报告 `5dd7459` 和 W5-R22G；中央合入为 `f253c94`、`b702616`。producer 资源、UID/GID 标签、PVC/task/attempt 绑定和有效租约持续观察修复接受。W5 对 409/410 仅做源码检查，未声称该负例实测。

发布前核对正式构造发现：`processHomeTask` 直接调用 `c.Now()`，而 main 不设置 Now，只有测试 helper 注入时钟。新增统筹回归 `TestCoordinatorHomeWithProductionDefaultClock` 使用 Now=nil、配置 StoragePolicy/WorkerID，实际执行失败：

```text
go test ./internal/controller -run '^TestCoordinatorHomeWithProductionDefaultClock$' -count=1
normal production clock must not panic: runtime error: invalid memory address or nil pointer dereference
FAIL
```

本机 fake HTTP 服务即可复现，无集群写入。不能发布此 Runtime；已给原 W3 [单点提示词](../coordination/workers/R22H-W3-default-clock.md)，使用已有 `c.now()` 并保留该默认配置回归。无需新 W5 轮次，统筹直接定向复测。

本轮仅整合源码、补 QA 和记录，未构建/导入/发布镜像，也未声称实时重查 Home 状态。最近现场记录仍是两新 PVC Bound、Home PROVISIONING；旧运行版本、账号、个人盘、配额和路由未改。修复后只更新一个 Runtime 镜像，正常续接现有任务；CPU 共享/隔离/停止重建及真实用户手动 NAS 备份仍待执行。同一完整阶段已有明确授权，不重复索要执行确认。
