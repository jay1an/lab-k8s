# R28 helper：主要逻辑通过，仅总期限收口后发布

2026-11-29，新加坡时间。已读原W2 a1a1a44报告/51d47a4产品；未改worker产品文件、未合流。

原三个回环HTTP目标中央独立复测通过。中央另从同源码缓存编译helper，新增黑盒10项：
9通过（精确409两次后200、身份/body一致、一次stdout；401/403/500/其它code/缺reason/
顶层reason/非JSON不重试；SIGTERM等待取消），1失败。

失败为总期限未覆盖在途/后续HTTP：100ms窗口，409后等至到期仍发第二个请求；第二请求
400ms后返回200，实测0.508s后exit0/输出成功JSON。当前仍有单请求4秒上界，并非无限等待，
但不满足总窗口含请求耗时。只原W2 R28F修deadline ctx及到期前检查，其他已过逻辑不重做。
新增入口scripts/review/r28-helper-boundaries.py，结果target/review-r28/helper-boundaries.json；
全部使用合成身份/回环服务/子进程，已关闭服务器和回收helper，无现场副作用。

安装路径已只读核实：Coder中/opt/lab/runtime由lab-platform-runtime只读PVC提供，local PV
是/data/lab-candidate-r8/runtime-pack；当前bin/lab-policy-helper及父目录root:root 0555。
更新只需用户终端原子替换这个二进制，维护现有manifest.files对应项和SHA256SUMS对应行；
不需新镜像、Pod重启或整包SHA审计。尚未请求sudo或准备可执行替换，待产品修复通过。

现网保持原helper，blush/Jupyter恢复状态不在本轮改动范围，不为测试再次启停。
原W1/W3/W4/W5暂无新任务，不新worker/自动消息；保.kube、W5原报告及用户文件/预算/旧路由。
