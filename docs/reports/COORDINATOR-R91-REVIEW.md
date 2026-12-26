# R91 审批与学生权限验收

2026 年 12 月 26 日，UTC+8。见[当前状态](../STATUS.md)、[工作区和训练并行申请](COORDINATOR-R90-REVIEW.md)及[实机训练与网盘验收](COORDINATOR-R87-REVIEW.md)。

## 管理员实际会遇到什么

旧页面提交的工作区申请可能附带一个永久用卡上限。对在账号管理中配置过的学生，应由管理员在学生设置中统一调整这个上限。审批页可以在已有额度内少批。未纳入学生管理的旧账号保留原确认流程。工作区临时扩额和独立训练申请继续分别受理。

在隔离库复现了旧审批把学生常规额度从 0 改成 1 并导致单独训练权限失效的问题。改后，即使通过老页面尝试越过上限，原申请仍在待审，学生的训练权限保留。指定型号的申请从两张改批一张时，按一张验证实际余量，保存型号、CPU 和内存。创建、审批、拒绝和取消都直接返回这次事务写入的状态和时间。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| Policy | `def6bde705dc`，二进制 `f20eeea21eda`，数据库 [0042](../../services/lab-policy/migrations/0042_pending_request_use.sql) |
| 门户 | `def6bde705dc`，`portal-r91-0339cabc5015`，切换前 `portal-r90-928ce93b3219` |
| Runtime | `ec199200981d`，二进制 `8a7d5584a93a` |
| 网盘 | `lab_papers`、`portal_link`、`lab_exchange_dav` 同源 `a4c2235a647b` |
| 账号后台 | `1ad1378f9aa2`，清单摘要 `08d970dd0500` |
| 个人盘文件服务 | 实验盘和项目共用 `0514f62e2a67`。独立项目目录用 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `662c44047b12`，读取 `b281d8642d1e` |
| 镜像和工作区 | `workspace-images-225acd3b3aed`，CPU `0f93e79f-b9d1-455a-9f6e-aa674db73886`，GPU `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |

## 验证和恢复

- [回归测试](../../services/lab-policy/internal/store/managed_approval_test.go)覆盖两种零常规额度的账号、硬件余量变动和按实际型号少批。[服务联调](../../scripts/review/local/approvals.py)对照当次审批结果与重新查询结果。隔离 Policy 并发、HTTP、账号测试以及门户 488 项测试和六组浏览器检查通过。
- [版本清单](../../scripts/operations/r71/versions.py)以一项变更描述一个相邻版本，自动生成暂停新入口时的对应组合。旧版 42 种组合与 43 条相邻切换路径逐项对照一致。预检、发布和回退前均按[兼容条件](../../scripts/operations/r71/service_compatibility.py)验证。
- 前端优先检查 [portal.py](../../scripts/operations/r71/portal.py) 的 `check-rollback`。出现旧审批问题时保留 R91 服务端，它会拒绝旧页面对受管学生的永久扩额。没有相应的数据迁移需要回滚。
- 现场先切 Policy，再切门户并核对 150 个静态资源，验收学生与管理员的手机、桌面页面和上版入口。原待审申请一条，全文摘要与 R90 一致。23 个存储声明和 6 个 Pod 的标识、绑定、所在节点、状态和重启计数未改变。54 项巡检通过。没有替现有学生提交、批准或撤销申请。
