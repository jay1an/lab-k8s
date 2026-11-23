# 原 W3：接通新 SSD 空间的扩容配置产物

继续 `/home/jay1an/coder/worktrees/w3-round6-joint` 原分支，从 `458bf79` 继续，不新worker/分支/工作树。中央 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16N-REVIEW.md`、`docs/coordination/workers/ROUND16P-FINAL-GAPS.md`。

你的初建中断恢复、Controller增长路径两个目标已由统筹独立通过，保持，不重写。当前剩余是你报告明确的实际部署缺口：`storageclass-ssd.yaml` 是可选未引用文件，`project.ssdObjects` 仍输出空 storageClassName；不能把该产物用于新SSD后再期待同一套PVC能增长。

1. 为本次尚未部署的新SSD空间完成受控的StorageClass/CSI能力配置到实际PV/PVC渲染及候选部署产物的连接。选项由管理员/Runtime配置决定，不接受普通用户传class/namespace/NFS路径。不要求W2另造同名协议；有最小跨组件输入必要时交具体字段/默认/来源，并继续其余独立工作。
2. 新PV/PVC所引用class必须真实存在于候选清单，扩容能力与所需CSI组件/安装输入明确；不要只有孤立YAML。通过离线最终渲染确认对应关系，并依据实际Kubernetes/驱动允许的更新方式设计。真实API/CSI/NFS仍留现场，不用fake PATCH成功当能力确认。
3. 既有空类卷、旧实例/Retain、Home/个人数据不自动改class/删除/迁移。旧空类卷遇增长要求时明确给不支持/待迁移状态或受控方案，不能无解释地永久配置中。新空间增长先改目标/请求，实际观测未达标仍不Ready；不把PV声明容量当实际内核硬限额。
4. 回归本轮两项中央目标与有影响的外来owner/source/旧claim实例拒绝；补最终新PV/PVC/class的一致性目标，不能靠只检查文件存在。先交小提交给W5，W5按新ref合验，不等整批报告才提供ref。

交 `docs/reports/W3-R16P.md`，产品ref、实际配置来源/调用链、最终离线对象、驱动依赖/现场前置、旧卷兼容行为及验证结果。仅本机合成/离线渲染，无root/SSH/kubectl（含只读现场）/真实PV/用户目录/系统盘/下载/导入/部署/自动消息，不代改W1/W2/W4。无需重做旧认证/Home/GPU/SHA。
