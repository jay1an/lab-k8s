# 原W2 R31K：关闭Home登记身份冲突

沿用原会话、工作树及分支，不新开worker/子agent，不自动联系其它会话。先读中央`docs/reports/COORDINATOR-R31J-REVIEW.md`。在你自己的R31J产品`3fbc81e`及报告`a72383a`上继续，统筹未合流/部署。只修本条，不返工已过观测、CLI、前端、公共claim配置或旧矩阵；不root/真实账号/Secret/库/集群/NAS/工作区操作，不下载/构建镜像/导入/推main。完成后本地提交明确文件。

已过：真实admission/decide的Home字段、错容器UID/GID与缺挂载拒绝、缺UID/Longhorn缺class拒绝、旧NFS空class兼容。保留这些。

尚未修：中央在同一合成owner注册home_identities=31031:31031，Home字段改成31032:31032后，真实admission/decide仍allow并把冲突值当成可信身份。现有owner binding/reservation验证没有比较这两份身份。

请在Policy准入读取可信Home事实时核对已登记不可变POSIX身份；存在冲突应拒绝，不能默默改库/重建身份/用Home值覆盖登记值或给测试硬编码。必要字段须有效，维持旧NFS合法兼容；如遗留记录没有独立identity，依据现有可信登记契约明确处理，不能为了测试把全部旧NFS拒掉。只改Policy及必要契约/针对性测试。

复现：

```bash
python3 /home/jay1an/coder/development/scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/worktrees/w2-round6-auth-evidence \
  --runtime /home/jay1an/coder/worktrees/w3-round6-joint
```

你的失败目标为`TestCoordinatorR31JRealDecisionHomeFacts/registered-identity-conflict-denied`，原正例/缺字段/旧NFS必须保持通过。Runtime缺Decision事实是原W3的并行任务，不改W3产品或中央判据；整链最终等双方。不要通过给所有readyHome fixture伪造相同身份掩盖冲突。

交`docs/reports/W2-R31K.md`及源码ref，列实际执行、无skip、兼容边界；不重跑已过全平台矩阵。W1/W4无任务，W5等统筹合流新ref后短复验。
