# R26G 复核：原两项已过，仅待启动锁作用域修正

2026-11-28，新加坡时间。已读取原 W3 c1a7823 报告，产品 faf5657；未改 worker 文件。

独立复测通过：parallel_dev、unreadable_dev、ensure_dev_test、check_workspace_startup，及
lab-runtime `go test ./internal/controller -run '^TestHomeInitScript' -count=1`。
唯一探针修复碰撞；不可读非空目录保留原 inode、无 backup 并明确失败。两启动入口脚本一致。
本轮未重复镜像、界面、网络或历史全矩阵。

尚有实际启动集成缺口：模板将脚本内联到启动 shell，修复分支的 FD9/flock 未在成功后释放，
会进入 Agent 生命周期；mkdir fallback 的 EXIT trap 同样要等整个 shell 结束。已进入修复分支的
另一工作区可能在锁上等待超时。源码检查不能由仅独立执行脚本后退出的单元用例覆盖。

新增中央 `scripts/review/r26-regressions/startup_lock.py` 在实际脚本后追加 Agent 阶段哨兵，
实际内核 flock 检查得到 continuation=true、lock_released=false、脚本 exit0，因此判失败。
使用普通 UID、本次临时目录；仅 root stat 模拟，未操作真实用户或集群。
证据 `target/review-r26/startup-lock.json`。原两个已通过回归的结果仍保留。

只交原 W3 R26H 短提示词，修复作用域/释放和 fallback 有界退出。W1/W2/W4/W5 无新任务。
W3 产品暂未合入，镜像/UI/网络离线结论保持；未导入镜像、发布模板/服务、改网络/路由，
也未启停现有工作区。现网仍 R25，保个人文件、PVC、预算、旧路由、.kube 与未跟踪 W5 报告。
