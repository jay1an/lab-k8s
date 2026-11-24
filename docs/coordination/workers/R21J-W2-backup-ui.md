# 原W2：只修备份列表与设置返回

现在开始，原w2-round6-auth-evidence。只改Policy和报告，读中央ROUND21J-UI-AND-PACK及W5-R21H。上轮已过主链不重做。

1. 修ListHomeBackups SELECT/Scan租约字段不匹配；按现有HomeBackup类型对齐，不重命名公共active/latest/items/backup_id。
2. settings GET和PUT均明确返回target_configured、target_state：沿用HANDOFF-R21H，空配置false/UNAVAILABLE，已配置true/READY；从Server真实启动配置派生，不返回目标地址/路径，不把配置状态当实际备份成功。

随机PG+真实cmd HTTP验：空列表200且items为[]；有PENDING/RUNNING/READY/FAILED行时列表200，active/latest正确；target空与已配两模式，GET/PUT字段均存在且值正确；POST→GET状态这条链不500。不能只在测试里手填Server字段。给W5小提交，报告W2-R21J；无新API/认证GPU全矩阵/现场写/下载。
