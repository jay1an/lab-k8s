# 原W5 R31P：只短验公共PVC配额接线

现在可开始，沿用原W5会话/目录，不新worker/子agent/分支/worktree，不自动联系其它会话。W1–W4已结束本项，无新任务。

## 固定输入

- 中央`/home/jay1an/coder/development`，分支`integration/review-round6-closeout`。
- 完整冻结ref：**c7608b54083355224d88ea1ce55d753dcd06d33c**，之后仅文档/QA可变。
- 读`docs/reports/COORDINATOR-R31N-ACCEPTED.md`、`docs/coordination/R31N-PUBLIC-PVC-QUOTA.md`和`contracts/r31/HANDOFF-R31N.md`。
- 不切换/reset中央，不修产品；只新增自己的QA/报告，保留他人文件与旧报告，不推main。
- 不root/构建/导入/部署/连真实账号/Secret/库/集群/NAS，不改Quota或启停工作区，不动`.kube/`。不下载、不全SHA、不重跑R31L已过准入/CLI/前端/遥测或旧矩阵。

## 最小实际链路

```bash
cd /home/jay1an/coder/development
python3 scripts/review/r31n-quota-review.py \
  --policy /home/jay1an/coder/development \
  --runtime /home/jay1an/coder/development
```

自建回环PG/随机库并清理。真实Policy handler输出完整JSON，交真实policy.Client及Validate→controller.desiredUser→project.UserObjects，核对三owner最终ResourceQuota。必需目标要实际执行，skip不计通过。

仅独立确认：

1. 同一服务端owner批准字段到bulk user，未批准为空，不由Pod/模板自报，不跨owner；不能只手填renderer再称真实链通过。
2. Home1Gi+两公共=3PVC/3Gi；Home100Gi+两公共=3PVC/102Gi；未批准Home1Gi仍1PVC/1Gi。个人Home容量、CPU/RAM/GPU/Pod预算保持。
3. 复用W3 `go test ./internal/project ./internal/controller -run TestPublicClaims -count=1`检查单份、重复/未知不额外计数、旧SSD相加、停用安全语义。只检查本轮输入/映射/投影，无需再造全平台矩阵。

没有阻断即可判本条源码候选通过。**现场尚未更新Runtime/批准配置，旧Quota仍1导致真实NAS预检失败是已知待部署状态，不据此要求worker改现场，也不把本次合成测试说成NAS已挂载。** 统筹在你通过后新建统一更新包，旧R31M包HOLD保留。

交中央`docs/reports/W5-R31P.md`；必要QA仅`scripts/review/w5-r31p-*`，明确提交自己的文件。报告包含固定ref、实际命令、通过/失败/skip与最短复现；没有新问题不扩大任务。真实NAS只读/写拒绝及模板发布由统筹随后联合执行。
