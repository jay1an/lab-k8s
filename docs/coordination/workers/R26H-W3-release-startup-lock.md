# 原 W3 R26H：仅收口修复锁的生命周期

沿用原树、分支和 faf5657/c1a7823。R26G 的唯一探针、不可读目录保留已由中央独立复测通过；
原 ensure_dev、两入口逐字一致性、HomeInit Go 目标也通过。不要重做这些功能、网络、镜像或 UI。

现在只修一项：**目录修复锁必须在进入 Agent init 前释放**。

实际模板把 ensure-dev.sh 内联到同一启动 shell，而当前 `exec 9>`/flock 没有成功路径释放；
无 flock 的 mkdir fallback 也仅在整个启动 shell EXIT 时清锁。不能把修复锁带进长期运行的 Agent。
另一个已进入修复分支的同用户工作区可能因此等到 10 秒超时。

中央真实普通用户文件系统/内核 flock 检查：

```bash
python3 /home/jay1an/coder/development/scripts/review/r26-regressions/startup_lock.py \
  --source /home/jay1an/coder/worktrees/w3-round6-joint
```

结果 `agent_continuation_reached=true, repair_lock_released=false, exit=0`，故整体失败。
只模拟遗留目录的 root 属主 stat，没有 root、真实用户目录或集群操作；锁检查是真实的。

可用独立子 shell/子进程限定整个目录例程作用域，或明确在所有结束路径释放，选择最简单可靠的方式。
两入口保持同源。成功后 Agent 必须继续；失败必须阻断；锁、trap、FD、shell 选项不要泄漏到后续 Agent。
flock 与 mkdir fallback 都应在临界区结束释放，保持并发保护、异常/信号回收和有界等待。
若保留 stale fallback，回收失败不能无限 continue，最多按既定等待时限失败退出。

只跑新 startup_lock、上一轮 parallel_dev/unreadable_dev 和原目录/入口目标；补一项修复完成后
另一个初始化不必等 Agent 结束的回归。无需重编镜像/下载/全矩阵或重新拍图。
交小提交与 `docs/reports/W3-R26H.md`。无 sudo/真实 API/Secret/集群/用户工作区启停，不新 worker。
W1/W2/W4/W5 暂无新任务；统筹收到修订后合流准备联合更新。
