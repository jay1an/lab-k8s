# 原W4：个人空间真正接Home备份

现在可开始，沿用`/home/jay1an/coder/worktrees/w4-round6-joint`，只改`web/lab-portal/`及自己的报告。读中央`docs/coordination/workers/ROUND21F-OFFLINE.md`与W5-R21。保留未提交的已有测试，不清其它任务文件。

R21 `BackupSection.tsx`仍调用getMySSDSyncSettings/updateMySSDSyncSettings/requestMySSDSync，新个人空间不能继续操作旧SSD同步。先做交互/目标测试，真实接线等W2 `contracts/r21/HANDOFF-R21F.md`小提交，不等其整轮结束。

新增类型化Home backup客户端，调用W2真实Home路由；active/latest状态、设置、POST后的刷新来自同一后端。当前任务/上次成功时间/手动和自动选择不相互冒充；失败保留旧成功时间、可重试，重复提交不多开任务。目标未配置/服务不可用清晰呈现，不降级假数据、不读旧SSD接口充数。

Home申请/扩容仍区分批准目标与实际值；提交/管理员配置后刷新，任务进行中有界轮询、终态停轮询，切用户清掉旧状态。普通流程保持中文和`/home/<短名>`，不另发/work或Scratch。

补真实LiveApi路由与组件测试：不得请求旧SSD接口；提交→读取进行中→成功；失败保旧时间/刷新；未配置禁用且有原因；切用户隔离。跑相关vitest/类型检查及必要构建，不重复全站截图。无真实账号/Secret/部署/下载；报告`docs/reports/W4-R21F.md`。
