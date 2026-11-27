# 原 W4：资源页配色与个人磁盘生命周期说明

继续原工作树 `/home/jay1an/coder/worktrees/w4-round6-joint`，同步中央
`integration/review-round6-closeout` 最新源码，保留你原来的未跟踪 QA 文件。只改 Portal。
延续已确定的 Coder 石墨深色中文界面，不另做大改版。按已安装 unslop 做本次可读性修订。

实际用户截图：
`/home/jay1an/.codex/attachments/1704f764-321b-40b3-9bf8-32d202b3d858/codex-clipboard-32fd24eb-60c0-4f62-a431-8ddbe657ea5a.png`。
不是缓存：中央源码 styles.css 的 `.summary-card` 仍 #fbfbfd，`.node-metric`/`.connection-row`
仍 #fff，而继承文字已变浅色。上次仅测 quota/request 漏了这些组件。

交付：
1. 统一资源页汇总/CPU内存/GPU/连接卡与同类嵌套卡的背景、正文、次要文字、边框和进度条
   主题变量；排查共享组件，不在末尾继续堆零散 !important。保持资源字段、筛选及授权不变。
   保留无GPU节点不显示GPU块、型号数量清单、分配/实际用量两种条的原语义。
2. 去除截图中控制节点“不接收普通工作区”的重复说明，简化重复解释，不删必要数据来源。
3. 个人磁盘兼容现有 fresh/stale/unavailable DTO：fresh显示数值/条/采集时间；stale仍显示
   最后已用和“上次采集，非实时”，无数据才未知；不能把 unavailable 残值当有效值或填0。
   W2同时补持久最后观测，接口字段原则不变，你可以先用样例完成页面。
4. 明确三种操作：停止=释放计算、保留可再次启动的工作区；删除工作区=移除工作区记录和
   配置、释放计算、个人盘保留；个人盘删除=另行独立危险操作，本轮不实现或借按钮触发。
   RAM/进程/容器可写层不承诺保留。现有工作区操作仍转交官方Coder，不新增假按钮/假接线。

验收：运行中央 `scripts/review/r25-resource-theme-check.cjs <源码根>`，正文/数值对比度
至少4.5；加测资源页/个人盘状态/原回归和生产构建即可。实际浏览器看资源页及逐卡展开、
工作区连接、个人盘，交桌面与窄屏截图真实绝对路径；fixture必须标明，不虚报生产截图。
不要只交首页截图。报告 `docs/reports/W4-R25.md`，交提交、构建和残余项。

可与 W2 同时开始，最终接口联调在 W2 小提交后；不下载/重做Coder中文全构建，不sudo/SSH/
集群/真实库/账号/用户文件/部署，不启停a1/a2，不新 worker，不做SHA/历史全矩阵。
