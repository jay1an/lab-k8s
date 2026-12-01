# 原W3 R31J：修复公共卷在授权前被拒的两阶段准入

沿用原工作树/分支，不新开worker/子agent，不自动联系其它会话。先读中央 docs/reports/COORDINATOR-R31H-REVIEW.md 和 W5-R31H.md。当前候选产品冻结15efad4，尚未部署；只修这条准入链，不返工已过的CLI/遥测/前端/旧矩阵，不root/读真实Secret/账号/库/集群/NAS，不启停现有工作区或改用户文件。顺带本地Git提交，不推main/构建/导入/部署。W1/W4无任务，W5等这两项修完再一次短复验。

## 新复现（不是重做已通过规则）

Handler.Review先调用staticViolationsForRequest(..., decision.Constraints{})做前置安全筛选，再请求Policy，最后按真实约束复验。现在models/datasets在空约束下就因“缺公共批准”被拒，真实Policy批准根本没有机会读取。中央完整Handler.Review正例返回403且policy_calls=0，之前只测最终StaticViolations没有覆盖这个入口。

## 最小修复

明确区分前置独立安全检查与取得可信decision后的最终授权检查。合法只读公共卷应能先通过必要安全检查并查询Policy，最后只有server-approved名单允许；缺批准/旧普通名单/去只读/别人Home/备份必须最终拒绝。
不能为了通过给所有请求预填永久PublicVolumeClaims、去掉整个前置筛选、禁用webhook/fail-closed或放开NAS网络。hostPath、privileged、hostNetwork等独立安全规则仍应尽早拒绝。最终真实Home claim/UID/GID约束必须生效，不能在事实缺失时悄悄跳过；W2会补actual admission/decide的可信字段。旧NFS的合法空class不等于缺少身份，协调字段后保兼容。
只改Runtime/准入消费者和针对性测试，不改Policy/前端/CLI/存储配置，不重跑已过启动分析/挂载清单/历史矩阵。

## 必须验证完整入口

用真实Policy输出经decision.HTTPProvider/StrictProvider进入Handler.Review；不能只手填Constraints或只调StaticViolations。批准Home+models只读应允许且实际请求过Policy；未批准、可写公共卷、错Home UID/GID、缺Home/伪造身份要拒绝。保原独立安全拒绝。

```bash
python3 /home/jay1an/coder/development/scripts/review/r31j-admission-review.py \
  --policy /home/jay1an/coder/worktrees/w2-round6-auth-evidence --runtime <你的树>
```

目前W2真实回复还缺Home事实，你可先修阶段处理及自己的完整模拟HTTP正反例；最终闭环等W2提交，不能改中央判据或用普通名单首项假装完整Home。中央用完整注册Home、固定合成Namespace/PVC、回环真实HTTPProvider，无生产访问。
交 docs/reports/W3-R31J.md 和源码ref，注明哪个目标独立通过、哪个等W2；不apply/导入/重启工作区。
