# R45 网盘第四轮复审

2026-12-14。两个工作树已交付。中央复跑 cloud-edge.py 和 cloud-regression.py 的 W1、W2 四项均通过。没有部署或触碰现场 NAS、账号和论文。

| 交付 | 复跑与处理 |
| --- | --- |
| W1 a64096b2 | 单测 18/18。真实隔离 DAV 验证两个库、分片中断、100 MiB、跨人读取、冲突反馈、撤权。发布器及相关测试合入 0ea410bf，保持关闭。 |
| W2 454924b4 | 单测 9/9。原版 Nextcloud 34.0.6 + groupfolders 22.0.7 集成通过。保留名拒绝和首批不变均通过。暂缓合入。 |

## 追加验收与并行修复

- [W1 任务](../coordination/workers/r45-cloud-04/W1.md) 对应 [初始化回归](../../scripts/review/r45/cloud-provision.py)。临时目录模拟 OCC 及权限，apply 实际创建 datasets/models，偏离预览的两个平级目录。模拟只读命令失败后仍返回 applied。禁止将该版本用于现场。
- [W2 任务](../coordination/workers/r45-cloud-04/W2.md) 对应 [真实 DAV 扩展回归](../../scripts/review/r45/cloud-thesis.sh)。原脚本仅给 admin2 加教师组，并未执行 admin2 或 platform 归档。中央追加指定管理员成功、普通用户拒绝。换用现场同算法的教师组后 DAV 200、归档拒绝。另用可归档身份提交“论文 #1.pdf”，归档 GET 404。显示名和实际 GID、模拟与真实 DAV 需要分开验证。
- W2 最终报告提交时间比 W1 晚约 8 分 32 秒。中央复跑一次原版集成约一分钟，含解包、装库、建用户和实际 DAV。提交时间无法还原重试或等待次数。新脚本复用同一实例执行扩展检查。

W3、W4 暂无新任务。后续仍需核验真实身份撤权、教师确认与 watcher 交接、NFS 和工作区只读同源，不开放未验收的上传或归档入口。
