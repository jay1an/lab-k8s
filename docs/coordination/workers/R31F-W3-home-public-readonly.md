# 原W3 R31F：真实Home下公共卷准入与模板最终接线

沿用原树/分支，仅修本轮范围，保留并行改动，不新开worker/自动发消息。先读 docs/reports/COORDINATOR-R31-REVIEW.md 和 docs/coordination/R31F-SHARED-CONTRACT.md。中央R31未合流/未上线，现网仍R30K；用户B一个工作区正在运行，不得为了验证启停/重建它、操作真实库/Secret/个人文件/NAS。原单项测试已过，不重跑历史全矩阵/全量SHA，不root/部署/下载新镜像。复现脚本位于中央 /home/jay1an/coder/development/scripts/review/；在中央运行或使用绝对路径，可用--w1/--w2/--w3/--w4指定工作树（producer-boundaries用--source）。修订及报告做本地Git提交，不推main。

启动分析本轮结论接受：已标明30s成因未证实、没有强行调参；不再重做或重启测速。只修以下接线。

中央Runtime原PublicVolume测试通过，但三个组合例失败：
1. HomeClaim=home-owner、VolumeClaims仅本人Home、PublicVolumeClaims=models时，static允许公共claim后homeViolations仍拒它。把已批准公共claim贯穿所有Home/静态约束，不能删Home归属检查。
2. W2旧格式仅volume_claims含models/datasets且没有public_volume_claims时，可写公共挂载被放过。保留名字的受控公共语义，缺公共批准不能用普通名单绕过只读/审批；与你W2修订一起验证实际Decide输出。
3. mount.readOnly=true但Pod的persistentVolumeClaim.readOnly=false仍被放过。检查volume引用和所有regular/init/ephemeral使用点；不能只测无Home的基础Spec。

四个公共PV均缺claimRef。渲染时给PV预绑定到精确owner namespace和models/datasets claim；保CSI ro/ROX/Retain，增加默认只读预检入口（Namespace/已存在对象兼容、驱动/固定NAS路径），不得覆盖已绑定PV/PVC。全NAS/备份/他人Home仍拒；不为CSI宿主挂载打开Pod直接NAS:2049。

模板：等待W1 R31F最终脚本再同步副本（直接比较文件一致即可，无全包SHA）。补固定WORKSPACE_HOME_VOLUME=服务端已绑定卷。不要把容器PATH重置为常量丢掉镜像已有Python/工具目录，应在可信入口前置/tmp/coder-bin并保原PATH；验证普通终端和metadata都能调CLI。GPU预算要小于metadata timeout；不改UID/Home权限。交模板离线验证和合成非root启动哨兵，不把复制脚本就算CLI实际可用。

复现：python3 scripts/review/r31-review.py --part runtime；中央r31-runtime-public_test.go三例。补PV claimRef及有Home/public只读正例/写负例。与W2先对齐服务端public_volume_claims，最终模板接线等W1；新docs/reports/W3-R31F.md。无现场apply或真实挂载。
