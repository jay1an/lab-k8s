# R32：工作区终端监控界面

2026-12-02，新加坡时间。用户尚未转发旧的“仅W3修PATH”提示词，现追加htop式监控、本工作区进程及占用、已分配GPU用量、正常换行。以下替代旧派工，不修改线上用户实例。

## 已确认

B workspace f3b80609、Pod UID5e56f3ae在t4-02运行，8vCPU/16Gi/0GPU，Home100Gi；NAS已只读挂/models和/datasets。工具已装好，登录bash的/etc/profile重置PATH导致裸命令找不到；非交互SSH和metadata已过，不代表登录终端已过。
当前默认命令实测返回一行JSON；render_text本身使用真实换行，并不是已证明的转义错误。临时可加--format text，但它不等于新的交互界面。
现有默认解释器Python3.13.5，curses模块可发现（完整导入/PTY渲染仍待验证）；CPU镜像无htop/nvidia-smi。当前0GPU不能当作GPU正例。

## 命令契约

- 普通TTY直接运行workspace-status默认全屏监控；TTY下--watch也进入监控。约2秒刷新，可调，支持q/Ctrl-C退出、暂停、CPU/内存排序、搜索/滚动及窗口缩放。
- --format json始终保持现有workspace_runtime_v1字段/语义，无ANSI/等待键盘；Agent显式JSON采集不改。
- 非TTY默认仍JSON，兼容已有脚本；无终端时不挂起。
- --format text提供中文、多行、MiB/GiB和条形图摘要，重定向无颜色控制符；text watch若保留，要明确分帧，不混JSON。
- 首轮只读，不做kill/renice或控制任务，不增加Root/hostPID/宿主/proc。

## 界面与口径

顶部CPU/内存/个人盘进度条，显示已用/上限和比例；CPU/RAM分母仅来自容器cgroup，不用宿主总核数/内存。总内存沿用memory.current含缓存；个人盘显示实际文件系统容量，不能把NAS32TB或根overlay作为个人额度。未知/采样中/无限明确区分，不造0。
中部当前容器进程表：PID、程序/命令、CPU占本工作区额度比例、内存RSS/占额度比例、状态/运行时间，默认CPU排序。CPU用真实单调时间差分，处理PID复用/退出/权限不足；RSS不能求和冒充含缓存的cgroup总内存。只读当前PID命名空间可见信息，不采environ，不向门户上传命令参数。
GPU区只列核对属于本工作区分配/可见范围的卡：型号、UUID、显存已用/总量、利用率和条形图。0GPU一行“未分配GPU”，隐藏空卡表；超时/工具缺失/可见性不匹配显示不可用，不假0或兜底节点全部卡。
GPU进程/显存仅在能可靠关联当前容器PID时展示；驱动PID与容器PID可能不同，不能只按相同数字认领。无法关联就明示，卡级占用仍可显示；不得从卡总利用率伪造逐进程利用率。

## 实现与验证

优先现有Python标准库/curses、/proc、cgroup和现有NVIDIA只读查询，不新增依赖或下载。兼容实际解释器，不用新版本才有的curses接口。采样/绘制分离，GPU查询有超时，退出恢复终端/回收自己的采样子进程。处理中文宽度、小窗口及进程名称控制字符，避免错行/终端注入。
W1只改deploy/workspace-observability-r31的工具/测试，保已有采样数学和JSON；若拆模块需明确文件安装清单。W3消费实际交付，修模板/启动环境/PATH，保镜像Node/Python路径及用户配置；共享Home初始化需幂等并发安全，不能手工逐用户修复。
必须有实际PTY证据（按键/缩放/退出、多行和单位）、少量受控子进程及假GPU边界测试。mock仅证明解析，不称真实GPU分配已验。当前用户实例不进入/修改/启停；真实GPU留正式批准窗口。

## 发送顺序

原W1、原W3两份可同时发，无需新开worker。W1先交CLI/文件清单；W3先PATH壳测试，最终安装与实际端到端依赖W1成品。W2/W4无任务；统筹合流后再给原W5本轮短验，不先验半成品，不重跑R31全矩阵或全SHA。小轮本地提交，远端保存点17fc6b1保持。

参考：[NVIDIA查询接口](https://docs.nvidia.com/deploy/nvidia-smi/index.html)、[Linux /proc](https://docs.kernel.org/filesystems/proc.html)、[Python curses](https://docs.python.org/3/library/curses.html)。只使用实际运行版本支持的功能。
