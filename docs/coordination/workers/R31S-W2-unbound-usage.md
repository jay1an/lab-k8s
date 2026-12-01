# 原W2 R31S：个人工作区用量接口补一个空值边界

仅原W2，沿用原会话/工作树/分支，不新worker/子agent，不自动联系其它会话。先读中央`docs/reports/COORDINATOR-R31R-LIVE.md`。R31控制服务/NAS/CLI/真实metadata主链已实际通过，不返工已过功能或全平台矩阵，不改Runtime/前端/模板/配额。

统筹离线发现一个独立边界：`handleWorkspaceUsage`调用`LatestBinding`后直接读`binding.CoderUserID`；该Store函数对无记录返回`nil,nil`，所以认证用户查询一个不存在或尚未登记的合法workspace UUID会触发recover并返回500，而应为404。新建工作区登记前也可能遇到此情况。现有本人已登记工作区正常，服务进程没有崩溃；不要因此回滚已生效NAS或清理真实数据。

最小修复：读取binding成员前显式处理nil。保留匿名401、他人404、本人正常链及其它现有错误语义，不新增任何猜测owner、假数据或宽限授权。只改Policy这个处理与必要针对性测试，本地提交。

中央复现（独立回环PG/随机库，必需目标无skip）：

```bash
python3 /home/jay1an/coder/development/scripts/review/r31s-unbound-usage.py \
  --policy /home/jay1an/coder/worktrees/w2-round6-auth-evidence
```

当前`TestCoordinatorR31SUnboundUsageIsNotFound`失败：HTTP500，期望404。源码位置`services/lab-policy/internal/httpapi/workspace_usage.go`，Store语义在runtime.go的LatestBinding。不要改中央断言或把Store所有无记录一律改成错误来影响其它调用。

补认证无绑定404，并保匿名401/跨owner404/本人有效数据的必要目标；只跑这些相关目标，不重跑R31配额/NAS/前端/旧矩阵/全SHA。交`docs/reports/W2-R31S.md`和源码ref。无root/真实账号/Secret/库/集群/NAS/构建镜像/导入/部署/工作区操作，不推远端；统筹定向复核收尾，无需另开worker或重做W5大轮。
