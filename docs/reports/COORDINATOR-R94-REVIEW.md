# R94 训练任务查询与交接验收

2026 年 12 月 26 日，UTC+8。参见[当前状态](../STATUS.md)、[R91 审批与 R92 账号巡检](COORDINATOR-R91-REVIEW.md)及[R80 至 R89](COORDINATOR-R87-REVIEW.md)。

## 找到上周的训练

[任务列表](../../web/lab-portal/src/pages/TrainingPage.tsx)现在展示显卡型号、数量和双卡 DDP。可以搜项目、脚本、参数、显卡或调度节点。[筛选](../../web/lab-portal/src/hooks/useTaskSearch.ts)在浏览器内执行，向服务端只发送每页条数和翻页位置。一次自动往前查最多 100 条旧记录。没有查完会给出“继续查找”。进入一条记录时暂停列表刷新，返回后保留筛选和对应的键盘焦点。刷新浏览器或切换账号后不保留关键词。

- [回归](../../web/lab-portal/src/tests/r58-training.test.tsx)模拟 121 条记录，覆盖限量补读、手动继续、实际命中数、循环翻页、权限失效和返回列表。门户 492 项测试、六组浏览器流程及 HTTP 联调通过。
- [浏览器复验](../../scripts/review/r64/taskflow.cjs)使用已有验收账号的 39 条记录，选取第二页的项目，重新载入后直接搜索，检查筛选、明暗切换、结果查看确认和参数复用。候选版本在 320、390、768、1024、1360 像素通过，正式入口复查 320、390、1360 像素，没有提交任务或启动工作区。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| Policy | `def6bde705dc`，二进制 `f20eeea21eda`，数据库 [0042](../../services/lab-policy/migrations/0042_pending_request_use.sql) |
| 门户 | `7fa9fbdea35a`，`portal-r94-8ed4b86e8e01`，切换前 `portal-r91-0339cabc5015` |
| Runtime | `ec199200981d`，二进制 `8a7d5584a93a` |
| 网盘 | `lab_papers`、`portal_link`、`lab_exchange_dav` 同源 `a4c2235a647b` |
| 账号后台 | `1ad1378f9aa2`，清单摘要 `08d970dd0500` |
| 个人盘文件服务 | 实验盘和项目共用 `0514f62e2a67`。独立项目目录用 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `662c44047b12`，读取 `b281d8642d1e` |
| 镜像和工作区 | `workspace-images-225acd3b3aed`，CPU `0f93e79f-b9d1-455a-9f6e-aa674db73886`，GPU `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |

[门户发布](../../scripts/operations/r71/portal.py)先投放两版都可使用的文件，再切换入口。发布后核对 158 个静态资源、回退预检、账号后台及全部 55 项巡检。保留原待审申请，切换前后 23 个卷声明和 6 个工作区及网盘相关实例的标识、状态和重启次数一致。当日更早时个人盘的辅助实例达到 24 小时上限后正常换新，工作区未重启。

## R93 交接检查

开发机先执行 `python3 -IBu scripts/review/check.py --preflight --committed --full`，依赖满足后去掉 `--preflight`。详见[本地验证](../../scripts/review/README.md)。初次完整运行时，嵌套临时目录过长，显卡模拟服务无法创建本地套接字。改用测试独占的当前目录后，在长路径和并发检测下连续 30 次通过。保留设备分配、释放和查询失败的检查。

这一轮没有改数据库、网盘扩展或师生的授权与资料。01 的[归档接收器](../operations/RUNBOOK.md#01-归档接收器更新)仍为 v1.0.0。正式论文的首次独立备份凭据以及校外网络需要单独核验。
