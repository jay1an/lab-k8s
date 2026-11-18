# 原W3：真实集群Lease时间格式，只修这处启动阻塞

继续原worktree/分支，不新开worker；不要重做wire/准入/publisher。W2/W3的上轮容量修复已过，新Policy已上线且数据备份完成。真实Runtime Pod运行且ready，但无Lease/无两用户Namespace；根因已用真实API server dry-run确认。

`internal/leader/leader.go:leaseObject` 用 `time.RFC3339Nano`，生成 `.379075318Z`。Kubernetes coordination/v1 Lease的metav1.MicroTime只接受6位小数；实际400：

```text
parsing time "2026-11-18T04:00:30.379075318Z" as "2006-01-02T15:04:05.000000Z07:00": cannot parse "318Z" as "Z07:00"
```

同一对象改成 `.379075Z`，server dry-run成功。`Acquire`的Create错误还被当竞争吞掉，故原日志只有listening。不要手工写Lease或NamespaceReady绕过。

中央新增 `/home/jay1an/coder/development/services/lab-runtime/internal/leader/coordinator_microtime_test.go`，直接验证真实leaseObject的两个时间字段、create/update两种rv；可只同步该QA文件，保留断言。

修正输出为Kubernetes MicroTime兼容UTC微秒，兼容现有lease读取/续约。非竞争创建失败应能记录实际原因，不把400/403都当正常race（可定点改错误返回，勿引入大框架）。跑新增wire回归+leader模块及必要runtime目标测试。仅本机，**不root/集群写/新镜像导入**；统筹负责重建单个Runtime镜像和实际续跑。交短 `docs/reports/W3-R14H.md` 与独立提交。
