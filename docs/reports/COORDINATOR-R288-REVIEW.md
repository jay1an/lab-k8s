# R288 发布清单、回退校验与交接入口

2027 年 1 月 2 日，UTC+8。维护工具在 01 的仓库中生效。线上服务仍是 R287，数据库、训练和用户存储保持原状。

## 从哪里接手

- [脚本索引](../../scripts/README.md)按开发、值班、发布和历史处理分开。[发布手册](../../scripts/operations/releases/README.md)说明如何从已提交源码生成候选记录，怎样核实现场步骤和可回退目标。
- 维护构建按实际发布顺序放在[清单](../../scripts/operations/releases/backend.csv)。[兼容条件](../../scripts/operations/releases/state.py)、[部署顺序](../../scripts/operations/releases/graph.py)、[编译](../../scripts/operations/releases/build.py)与[现场切换](../../scripts/operations/r71/backend.py)各自维护。纯程序变更只需追加对应的构建记录。新数据迁移仍需显式定义升级、校验和回退条件。
- [十个旧入口](../coordination/history/operations/README.md)逐一核对原内容后以文本保存。已有调用方的旧代码保留。Go 服务检查加入排版校验，修正了一份旧测试文件的格式。

## 验收范围

| 检查 | 结果 |
| --- | --- |
| 与拆分前的 `64286a2f` 对照 | 132 个状态、133 条正向路径、266 个双向操作结果以及原来的 13 组版本条件一致。非相邻切换仍会被拒绝 |
| 离线重建 | [六项服务程序](../../scripts/review/service_builds.py)逐项匹配原摘要，涵盖当前版本、回退程序与采集器 |
| 仓库副本 `ab9860bb` | 运维主套件 552 项及专项套件通过。Policy、Runtime、Resources、个人网盘服务和共享模块通过格式检查、静态检查和竞态测试 |
| 现场核实 | `backend.py verify r287` 通过。向 R286 回退的 `check` 通过服务端预演。未实际回退、未重启工作区 |

复核时可运行 `python3 -IBu scripts/review/check.py --committed --only docs ops policy runtime resources exchange --race`。另在保留完整历史的仓库中运行 `python3 -IBu scripts/review/service_builds.py`。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| 后端组合 | `r287` |
| Policy | `936931298a66`，二进制 `c8d6862fec48` |
| Runtime | `a0279a102bc9`，二进制 `3cdf60bce05a` |
| 门户 | `936931298a66`，`portal-r286-bba6ad4cb055` |
| 账号后台 | `30566b30b9de`，清单摘要 `8431333007bd` |
| 网盘扩展 | `lab_exchange_dav` `a4c2235a647b`、`lab_papers` `96312cf87975`、`portal_link` `b66ff46df9ee` |
| 01 论文接收与 02 批量导出 | `archive.py` `bee18703886b`，回退版 `537be6b34807` |
| 实验盘文件服务 | `94216205f9b5`，二进制 `0514f62e2a67` |
| 独立项目文件服务 | `d03b6bb0917d`，二进制 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `84c521e118ef`，二进制 `662c44047b12`，读取 `8b15a64a5bda`，二进制 `33cec9d2b533` |
| 镜像目录 | `workspace-images-225acd3b3aed` |
| 工作区模板 `lab-cpu-small` | `0f93e79f-b9d1-455a-9f6e-aa674db73886` |
| 工作区模板 `lab-gpu-t4` | `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |
