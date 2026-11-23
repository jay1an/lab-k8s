# 原 W2：修自动同步查询并验证真实循环

继续 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 原分支，从 `f8e0a49` 继续，不新worker/分支/工作树。中央根 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16N-REVIEW.md` 和 `docs/coordination/workers/ROUND16P-FINAL-GAPS.md`。已通过的字符串generation、实际完成时间、个人身份和claim保持，不重做旧矩阵。

实际PG16的 `DueSSDSyncOwners` 报42883：`timestamp with time zone < interval`。修正 `$1 - CASE frequency … interval` 的参数时间类型/表达式，保留enabled、频率、READY、last_attempt和单活动任务语义，不用吞异常返回空列表。然后必须验证真正 `StartSSDSyncScheduler` 会产生任务，不能只把查询拼成可编译Go。

先交产品小提交供W5，运行中央增量入口到绿：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite scheduler --storage-ref 2817c38 --policy-ref <W2新ref> --runtime-ref 458bf79
```

旧ref失败目录 `target/review-ssd-native/run-d904395a/`，两目标：真实资格查询+真正loop。测试从实际API/原Runner开通，query/loop修复后继续检查手动与自动合为一活动任务，任务实际完成后关闭开关，推进30天经过多个tick仍无新任务；不能让残留PENDING掩盖关闭开关失效。不要删除/skip断言或把没有任务当自动功能通过。

只在自己的随机PG里测试，缓存PG16 bin `/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin`、动态库同包 `usr/lib/x86_64-linux-gnu`，当前55432可能已停。可在本次自己的新0700目录初始化独立回环PG，用完DROP随机库并停止自己的PG，不打开旧PG数据、不用sudo。共享runner/严格dbtool用法已提供。

交 `docs/reports/W2-R16P.md`：提交、实际命令/输出、query与loop/关闭后不再调度结果及未执行项。只本机合成，不root/SSH/kubectl/真实库/Secret/实际/data/下载/导入/部署/自动消息，不代改W1/W3。W5将按新ref合验，不要求重跑认证/Home/GPU/SHA。
