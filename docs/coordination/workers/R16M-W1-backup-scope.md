# 原 W1：同秒代次与原生节点范围两项小修

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 当前 `6821385` 及原工作状态，不新开 worker/分支/工作树。中央文档在 `/home/jay1an/coder/development`：读 `docs/reports/COORDINATOR-R16L-REVIEW.md`、`docs/coordination/workers/ROUND16M-PARALLEL-CLOSURE.md`。W2 `76cc61e` 现成可用，不等待新契约。实际 report、读回和基础恢复已通过，不重做。

1. 修实际 `SSDExecutor.backup` 代次生成/发布：当前 `gen-<秒>` 导致同秒第二次或失败后立即重试撞旧目录。使用每次实际发布可区分的代次，保留 `gen-` 字符串契约；同秒连续任务、失败后立即重试、进程重启均不能覆盖/删除上次成功代次。原子发布仍要有失租 guard；同一任务重放保持幂等或明确可恢复结果，不用 sleep 等下一秒绕过缺陷。平台manifest与用户manifest.json分离、空目录/二进制恢复保持，不删除既有备份格式。
2. 修实际 `SSDClient.claim` 与循环接线：从受控执行器配置取得 `backendId`/`node`，原生 claim 发送 `backend_id`/`node` 给W2已有过滤接口；不能先领取别节点任务再报FAILED，也不能仅在测试手工加字段。现有实际 `SSDTaskRunner(client,executor)` 和生产入口都必须在首次claim前绑定正确范围；缺必要配置在领取前明确拒绝，用户请求不能成为执行范围。构造方法可保留合理兼容，但受管循环不能退回任领。W2字段已支持，无需修改它的产品或等待它。
3. 先提交两项产品，给W5新ref；自己用共享入口验证：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite lifecycle --storage-ref <W1新ref> --policy-ref 76cc61e --runtime-ref 8e8cc05
```

当前旧W2的完成时间目标会失败，不能因此跳过W1目标；W1同秒备份/恢复和原生节点范围必须过。W2新ref到后可再以新ref验证完成时间，最终由W5汇总，不重复旧全矩阵/认证/Home/GPU/SHA。

原生范围目标使用 `SSDTaskRunner(client,executor)`：node01循环遇只有node02任务时须不租该任务、attempt仍0/PENDING。API带范围过滤本身已经过。不能只把错误码改成不显错或先租后还回队列。测试新后端配置是真实/tmp/fake，不能写实际/data。

交 `docs/reports/W1-R16M.md`，小提交、实际命令/输出、范围配置的生产调用点、代次/恢复结果和未执行项。仅自有合成/临时文件/随机PG finally DROP；无root/SSH/kubectl/真实库/Secret/个人目录/下载/导入/部署/自动消息/新worker。只/data SSD保系统盘和既有Home/workspace，不代改W2/W3。
