# 原 W5：两份试点包齐备后验收

当前输入：W1 `f6f9e90`，包 `/home/jay1an/coder/target/ssd-pilot-r17/host-r17-20261123`。W3初包 `/home/jay1an/coder/development/target/ssd-pilot-r17/platform-4d173524` 仍标W1入口pending；**等W3-R17F给出接线后的新包路径，再启动完整验包**，不拿旧包作最终通过。

**稍后再发，现在不要启动。** 等W1-R17主机包与W3-R17平台组合包明确对应版本和路径后执行。中央 `/home/jay1an/coder/development`，先读 `docs/reports/COORDINATOR-R16P-REVIEW.md` 和 `docs/coordination/workers/ROUND17-SSD-PILOT-PREP.md`。本轮业务/合成目标已按范围接受，不重跑所有旧矩阵。

只验最终交付包实际执行路径：默认只读/计划，无root情况下能检验依赖与正确拒绝；错误挂载/UUID/根盘回退/路径逃逸/unknown限额/缺token/缺CSI或class/缺输入失败阻断，不能留旧绿色可执行产物。生产入口不得Fake或依赖worker工作树；候选最终class/driver/模板helper/镜像/namespace范围一致，W1 API任务、受保护身份和后端配置串起来。

在明确fake系统边界与自有临时目录演练安装步骤、升级/失败回退和保数据，不实际sudo/systemd/mount/kubectl/SSH。只读阶段不写系统目录或创建用户盘；写入阶段回退不删Home/个人文件/PV/PVC/备份。NAS失挂载不能本地回退；普通Pod直RPC拒绝及真实内核EDQUOT是现场门槛，包必须保留正确不开放状态，不能伪造通过。

交 `docs/reports/W5-R17.md` 与可复现检查：按当前两包的真实路径运行，给出通过/失败/需用户现场输入。把最终需要操作者执行的只读检查、批准后安装、验证/保数据回退命令整理准确；不要只对源码中的同名函数做测试。无新worker/工作树/分支/自动消息/下载、真实库/Secret/实际/data/用户workspace操作。统筹复核后再组织用户sudo和小容量联合验收。
