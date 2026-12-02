# 原 W1 R34P：修实际observer/归档入口，完成受限retire动作

沿用原会话/分支，接a4b5344，不新worker。先读中央docs/reports/COORDINATOR-R34M-REVIEW.md及自己的R34M任务。中央管理员盘/备份已实际通过，不能回退或重跑；本工具未上线。本轮不root/实际host/集群/NAS写，不读真实Secret，无下载/SHA/旧矩阵。

只在你的host工具修本轮已复现点，别停留在plan通过：

1. observe_execute真正新增缺失管理员entry，保留其他用户；NFS自动解析的路径要用于execute。验证JSON版本/路径，原子写保留mode/owner，用安全临时文件。更新后重启Longhorn observer以刷新LoadCredential，再按需要刷新NFS observer；不要只重启NFS。失败要非零且有可恢复状态，不能报成功。普通用户临时文件+mock systemctl必须直接调用实际execute覆盖缺entry、自动路径、两observer加载；不需要真实root。
2. archive真实入口固定control、/data ext4 UUID885c6f80-ad07-4926-a066-46a997e380d8、源/data/lab-longhorn-backup、目标192.168.1.201:/nas下platform-backup独立legacy-control-r34子目录。不得用任意--source/--target代替白名单；验证实际挂载来源及边界，拒绝symlink/路径穿越/来源前后变化。实现或清楚封装本次自建临时挂载及清理，不能把所有关键步骤留给用户临时手写。
   隐藏项/小文件内容读回、源元数据清单；NAS允许99:99，不chown UID0。不声称未做到的owner保留。失败保留源与状态，合法本次部分归档可安全续接，未知非空目标拒绝。实际执行失败不能清空NAS目标重来。
3. retire路径必须精确规范化且解析后在批准对象内，不能用startswith+ADMIN子串授权。真实旧admin路径用UUID去横线，旧member为ef9e04e75ecd42488d0f00eaf4a11286；不能放行admin/../r22或symlink跳转。只允许统筹提供真实白名单，保护r22及/data/longhorn，不猜旧目录。
4. retire --execute现在无动作。实现已批准范围内可审阅的逐阶段动作，缺实际RETIRE-READY事实仍拒绝；禁止把任意8个合成true当现网验收。control/compute分角色，固定host，只处理既定专用unit/exports/目录，维护原任务明确的保护对象。不要停internal tunnel/Longhorn observer或整批lab-storage-*，不动iSCSI/multipath/系统盘。若某项仍缺输入，明确该phase blocked，不能overall成功/命令返回0但executed=false充当执行完成。

原R34M 4项及新增几个真实execute路径目标测即可。中央脚本scripts/review/r34m-retirement-probes.py的前6个是已复现行为证据，若重构入口请给等价实际CLI/函数复现，不改判据掩盖问题。归档/删除正反例用临时目录及注入的假host操作，不增加可在现网绕过校验的测试环境开关。

与W2 R34P可同时开始；最终host退役的真实前提仍等W2与统筹现场清退，准备工具不必等待真实删除。交docs/reports/W1-R34P.md/ref/短命令结果，本地提交不push，不自动联系其他会话。W5等本轮收口再开始。
