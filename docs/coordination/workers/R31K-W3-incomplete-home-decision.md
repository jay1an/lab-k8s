# 原W3 R31K：拒绝缺少个人盘身份的允许答复

沿用原会话、工作树及分支，不新开worker/子agent，不自动联系其它会话。先读中央`docs/reports/COORDINATOR-R31J-REVIEW.md`。在你自己的R31J产品`9fb6e06`/报告`15e921e`上继续，统筹未合流/部署。只修本条，不返工模板CLI/公共PV/NAS清单/启动耗时/前端或旧矩阵；不root/真实账号/Secret/库/集群/NAS/工作区操作，不构建镜像/导入/推main。完成后本地提交明确文件。

已过：前置结构检查与最终授权分离，实际完整Handler.Review对批准Home+models只读允许，policy_calls=1；W2新的真实Home字段已能让Runtime拒错误容器UID/GID和缺挂载。

未过：从这份真实Policy允许答复逐项删除constraints.home_claim、home_uid、home_gid，经实际HTTPProvider/StrictProvider进入完整Handler.Review，三个目标全部仍allow。StrictProvider未检查必需Home事实，homeViolations空claim返回/零UID-GID跳过。这是上轮已要求的缺事实拒绝，不是让你重做两阶段安全筛选。

在受管工作区最终准入链拒绝不完整或无效的个人盘允许答复；缺claim或缺/无效UID/GID不能解释为无需个人盘。保留已有允许的可信格式兼容，但不能从普通claim名单或用户标签猜身份。旧NFS storageClass为空合法，不要求所有后端都有Longhorn class。前置筛选不携带Home约束是正常阶段，不能误伤；Home初始化专用流程、独立hostPath/privileged/hostNetwork拒绝和最终公共卷批准/只读约束保持。

复现：

```bash
python3 /home/jay1an/coder/development/scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/worktrees/w2-round6-auth-evidence \
  --runtime /home/jay1an/coder/worktrees/w3-round6-joint
```

你的失败目标为`TestCoordinatorR31JIncompleteDecisionFullReview/{home_claim,home_uid,home_gid}`；必须经真实HTTPProvider/StrictProvider和完整Review拒绝，不只手调StaticViolations或改中央断言。补最小相邻反例确认缺公共批准/可写公共挂载仍拒，批准完整Home+models只读仍允许并实际查询Policy。W2的登记身份冲突由原W2并行修，你可独立做本项，最终闭环等双方。

只改Runtime与必要针对性测试/契约，交`docs/reports/W3-R31K.md`及源码ref，列实际执行与未做事项；不重跑已过全平台矩阵。W1/W4无任务，W5等统筹合流新ref后只短复验。
