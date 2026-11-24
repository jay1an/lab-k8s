# 原W5：只复验两个接口与长任务恢复

W2小ref及W3目标结论到后发送，沿用原验收树。读中央ROUND21J-UI-AND-PACK，已过Home/备份/准入/OCI主链按原结论接受。

随机PG+真实cmd HTTP：列表空/非空均200；PENDING/RUNNING/终态active/latest正确；settings GET及PUT在配置/未配置两种启动模式均含target字段，实际响应可供现有W4 LiveApi使用。POST→读状态→终态→上次成功时间不再报错；失败保时间。

补过期重领attempt增加/旧lease拒绝/Runtime跨到期及重启恢复，不能只测Store claim。仅在自有随机库参数化更新租期或用测试时钟，不碰真实库。若发现新的具体阻断，给最小触发，不扩全矩阵。

W1只核归档标准读取/全名/init归档与SC compute-only字段；真实import/CSI留联合窗口。短报W5-R21J；无root/SSH/现场写/下载，无额外SHA/回退包。
