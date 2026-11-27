# 原 W2 R25F：只补持久用量的故障回退

沿用原工作树/分支，继续你 8ad1723；原迁移/DTO/单调写入/正常metadata读取已接收。
不要重做整个磁盘模块。以下中央真实隔离 PostgreSQL 回归四例均失败：

```bash
python3 /home/jay1an/coder/development/scripts/review/r25-regressions/run-policy.py \
  --source /home/jay1an/coder/worktrees/w2-round6-auth-evidence
```

它启动/回收自己独立的回环 PG，Go overlay注入中央用例，不修改你的产品文件，也不读真实库。

`internal/httpapi/disk_usage.go` 仍有四处缺口：

1. ListOwn 返回错误时直接 unavailable，没有取已存观测；
2. ListOwn JSON 不合法同上；
3. 元数据耗尽5秒ctx后，再用同一已超时ctx读库，缓存读失败；
4. Workspaces=nil 在函数开头被拒，当前owner/卷明明已有缓存也不返回。

只修这些分支：同owner/当前卷的有效持久值在上述情况下仍返回原数值、原observed_at，
超过120秒为stale；从无记录继续null。可以先用有界父上下文读取持久值，再做有界采集，
或独立划分预算，但不要context.Background脱离请求取消，也不扩大原整体超时。
保持已有metadata身份/数值验证、换卷隔离、乱序不覆盖、共享盘不累加。

跑上述四例、原两个Store/HTTP用例和相关超时回归后交 `docs/reports/W2-R25F.md`。
不启停a1/a2、不访问集群/真实库/Secret、不部署、不新worker/分支、无SHA或全矩阵。
可与W4同时做；两者修完由统筹合流，W5后置。
