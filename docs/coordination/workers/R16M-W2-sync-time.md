# 原 W2：最近成功时间使用实际完成时间

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 原分支，从 `76cc61e` 继续。中央目录 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16L-REVIEW.md` 及 `docs/coordination/workers/ROUND16M-PARALLEL-CLOSURE.md`。原四项基本链已过，本轮不重开、不等W1新契约。

只修实际 `ReportSSDTask` 的 sync 成功路径：当前task.completed_at已保存生产者时间，但ssd_sync_settings.last_success_at仍写接收now。改为确认发布的生产者完成时间；updated_at可记录接收/状态更新时间，两个意义不要混用。保持完成结果/lease/owner/revision校验、失败保上次成功、任务幂等；缺完成结果或未发布不能提高成功时间，不伪造成功。W1同步代次字符串与已保存generation/mode/files/bytes保持。

统筹目标使用有效时间线：12:00公开API创建任务并领取，原生W1 Runner真实临时文件12:01备份完成，12:02实际Client回报，仍在12:05租约内。task正确12:01而settings却12:02，已独立复现；不要复用W5原“创建前已完成”的无效fixture。

先交小提交给W5，执行：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite lifecycle --storage-ref 6821385 --policy-ref <W2新ref> --runtime-ref 8e8cc05
```

旧W1的同秒代次/未发范围两项仍会失败；本worker完成时间目标须过，不因整体非零跳过。W1新ref到后W5整合最后三项；不扩大重跑旧全矩阵/认证/Home/GPU/SHA。

交 `docs/reports/W2-R16M.md`，实现提交、实际命令/输出、有效时间线/失败保留/重放结果、未执行。只合成本机/临时文件/自有随机PG finally DROP；不root/SSH/kubectl/真实库/Secret/用户数据/下载/导入/部署/自动消息/新worker，不代改W1/W3。W1将直接用现有backend_id/node过滤字段，本轮不引入另一套claim协议。
