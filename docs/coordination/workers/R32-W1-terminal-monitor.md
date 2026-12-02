# 原W1 R32：工作区专用htop式终端监控

沿用原W1会话、/home/jay1an/coder/worktrees/w1-platform-storage及原分支，不新worker/子agent，不自动联系其它会话。先读中央/home/jay1an/coder/development/docs/coordination/R32-WORKSPACE-MONITOR.md；中央当前94f1246。与原W3可同时开始，不返工R31后台/门户/配额/NAS。
你当前c2e4484的deploy/workspace-observability-r31/workspace-status.py是工具源。用户要求看到本工作区运行程序和CPU/内存占用，像htop，并能看分配显卡。默认单行是JSON，现有render_text有真实换行，别误报为转义bug。

## 工具范围

普通TTY裸命令及TTY --watch默认全屏TUI；--format json和非TTY默认JSON保留R31契约，无ANSI/键盘等待。--format text变成中文多行、MiB/GiB/条形图摘要。约2秒刷新、退出/暂停/CPU或内存排序、搜索/滚动、窗口缩放，退出恢复终端。
顶部CPU/RAM上限只取本容器cgroup，个人盘只取Home，不用宿主总量或NAS共享容量。中部进程表包含当前可见PID、程序/命令、CPU占工作区额度百分比、内存RSS及比例、状态/运行时间。按真实单调时间差分，防PID复用/计数下降/退出/权限缺失；RSS不求和代替含缓存的cgroup内存。默认进程名、按需展开命令，不读environ、不上传进程参数。
GPU区按共同契约列核对分配的型号/UUID/显存已用与总量/利用率。0卡一行未分配；缺工具/超时/不匹配显示不可用，不露节点其它卡或假0。只有可靠映射到本容器的GPU进程才能显示进程显存；驱动host PID不能硬套容器PID，不用卡总利用率伪造逐进程利用率。

## 兼容与交接

优先现有标准库/curses，无新依赖/下载。默认镜像Python3.13.5、curses可发现但需实际导入/PTY；登录shell可能选到另一个系统解释器，要与W3对齐。保已过采样数学和workspace_runtime_v1字段语义，metadata JSON保持轻量，不默认附整张进程表。如拆模块，给W3完整安装文件清单，不只入口。
只改deploy/workspace-observability-r31及必要测试/报告，不改W3/W2/W4目录、共享镜像缓存。无root/真实账号/Secret/库/集群/NAS/工作区操作，不读取用户文件或启停实例。

## 必须实际验证

在临时目录用受控短时子进程/PTY验证真实多行、单位、刷新、排序、CPU差分、进程退出/复用、窄屏/中文宽度、缩放、q/Ctrl-C恢复及采样超时，不能只输出模拟截图或字符串断言。假GPU覆盖0/1/多卡、缺工具/超时/未知/可见性不符/PID不可关联，不当成真实GPU试验。不做节点压测。
先交CLI接口/文件清单及最小启动方式供W3消费（经统筹，不自动消息）；最终docs/reports/W1-R32.md列源码ref、实际PTY证据、兼容模式和未验真实GPU边界。本地Git提交，小轮不push，不旧矩阵/全SHA。
