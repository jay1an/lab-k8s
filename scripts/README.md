# 脚本入口

在仓库根目录运行。先按目的选入口。带轮次的目录中仍有现网依赖，不能只按编号判断是否可用。

| 要做的事 | 从这里开始 |
| --- | --- |
| 确认自己打开了哪一版代码 | `python3 -IB scripts/operations/labctl.py versions` 读取本地清单。线上以[值班检查](operations/README.md)为准 |
| 开发和回归 | [本地检查](review/README.md)在独立环境中验证。`scripts/review/live_gpu/` 会实际申请训练资源，需单独安排 |
| 值班与排障 | [运维索引](operations/README.md)按任务列出只读命令与执行位置 |
| 变更现网 | [发布与回退](operations/releases/README.md)核对服务、版本和兼容性。先在提交副本验收 |
| 个人盘与实验盘 | [存储服务](../services/lab-storage/README.md)和[值班手册](../docs/operations/RUNBOOK.md)说明数据归属。`storage/` 包含低层修复工具，日常巡检不需要运行 |
| 核对旧报告 | [已退役操作](../docs/coordination/history/operations/README.md)和对应 Git 提交保留历史路径 |

退役工具前，核对直接调用、模块导入、服务启动参数、安装包和恢复路径。已有调用方先迁移并通过回归，再整理旧入口。
