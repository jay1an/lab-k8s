# 原W4：按真实producer JSON校准备份交互

现在开始，无需等W2整轮；沿用`/home/jay1an/coder/worktrees/w4-round6-joint`，只改Portal及报告。读中央ROUND21G-CLOSE-LOOPS和已存在W2绝对HANDOFF-R21F路径，保留其它任务未提交测试。

W2 GET /me/home/backups实际是items/active/latest，task字段backup_id；你当前HomeBackupStatus读active_task、HomeBackupTask定义task_id，LiveApi原样return无转换。修类型/客户端显式归一或直接消费producer字段，确保active任务触发禁重复、轮询和终态刷新。

target_configured/target_state按W2真实字段处理；未配置不能因HTTP200就启用立即备份，设置/状态读取失败不假装空闲。保留开始/失败不改上次成功时间、切用户隔离和有界轮询。

补使用W2真实HTTP响应JSON（不是手造active_task）的LiveApi→组件测试：PENDING/RUNNING禁重复并刷新、READY停轮询更新成功时间、FAILED保旧时间、target未配置/读取错误明确提示。报告W4-R21G，相关测试/类型检查即可，无全站矩阵/现场写/下载。
