# 原 W4：统一个人 Home 页面与响应式状态

现在开始，沿用 `/home/jay1an/coder/worktrees/w4-round6-joint`，只改 `web/lab-portal/` 与自己报告。读中央 `/home/jay1an/coder/development/contracts/R21-LONGHORN-HOME.md`；先做页面/交互，真实API接线等W2 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence/contracts/r21/HANDOFF.md` 小契约，不等后端全完成。

- 合并Home与SSD入口为一个中文“个人空间”，不让用户分别申请NAS Home和/work。显示 `/home/<短用户名>`、本人多个工作区共用、批准/实际容量、已用bar和状态；未知用量显示未知，不能当0或伪造百分比。
- 管理员按用户配置不同容量，成员走已有申请/扩容审批；不要自行发明新接口。提交/配置/扩容后立即刷新me/home/用户行，进行中适度轮询，失败显示原因可重试，不能无限“配置中”无反馈。
- 展示立即备份、自动备份选择、上次成功时间及当前状态；目标未接好明确未配置。成功完成才更新历史时间，失败保留旧时间，重复点击不创建重复任务。
- 不展示Scratch业务入口；用户无需理解Longhorn share-manager等实现细节，不把旧NAS或镜像缓存当个人空间统计。现有CPU/GPU资源页面与连接入口保持，不重做旧页。

运行现有类型检查及本次真实客户端字段/刷新/失败/未知量的目标测试。fixtures只用于开发测试，不给生产模式假数据/假登录。无需全站截图矩阵/旧浏览器验收/额外SHA。依赖用现有Node缓存，缺项交W1。无root/SSH/真实服务写入，完成 `docs/reports/W4-R21.md`，附最少可看的页面/测试结果。
