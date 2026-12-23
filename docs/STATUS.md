# 当前状态

更新于 2026-12-24 新加坡时间。中央目录 `/home/jay1an/coder/development`，分支 `integration/review-round6-closeout`。早期决策和验收细节可查 `git show a15b74a1:docs/STATUS.md` 及[历史归档](coordination/history/STATUS-before-r34j.md)。

## 学生入口

- [门户](https://coder.lab.apple1ab.site/lab/) 汇总本人工作区、GPU 任务、可用额度和文件。可直接启停、打开应用或终端。保留官方 [Coder](https://coder.lab.apple1ab.site/) 和 [Nextcloud](https://cloud.lab.apple1ab.site/) 入口。三者共用 Keycloak 身份。[登录与跳转](reports/COORDINATOR-R66-ENTRY.md)已核对首次和已有会话。未配置邮件，密码重置由管理员处理。
- 新工作区默认 CPU，可选通用 JupyterLab、VS Code 或交互式 T4 PyTorch。[基本环境](reports/COORDINATOR-R55-REVIEW.md)支持[安装依赖与重启持久化](reports/COORDINATOR-R54-ONLINE.md)。[个人 CPU 镜像](reports/COORDINATOR-R57-LIVE.md)仅验收账号的一份已审核镜像，新增上传关闭。
- [新建 GPU 任务](https://coder.lab.apple1ab.site/lab/training/new)支持 CPU 写代码，独立提交单卡 T4 训练。也可在新版工作区的项目目录执行 `lab train python train.py`，打开链接确认。每人同时排队或运行一项。任务与工作区共用 CPU、内存和显卡额度。训练环境固定，按需从项目依赖清单安装支持的包。运行阶段不出网。
- 训练向 r22a、r22b、r44qaabf396 开放。审批不占卡。停 CPU 后独立任务继续，最终回收计算资源。结果位于 `~/LabRuns/<任务编号>/project`，日志在同级 `console.log`。支持选一个只读数据目录。交互式 GPU 工作区默认手动停止，可选 1、2、4、8 小时自动停止，可能随活动顺延。
- [使用与实卡验收](reports/COORDINATOR-R58-LIVE.md) · [工作区和任务记录](reports/COORDINATOR-R64-PORTAL.md) · [停机和结果访问](reports/COORDINATOR-R65-PORTAL.md) · [临时额度](reports/COORDINATOR-R68-TRAINING.md) · [项目内数据](reports/COORDINATOR-R69-TRAINING.md) · [显卡统计](reports/COORDINATOR-R70-CAPACITY.md)

## 文件与归档

| 入口 | 位置和规则 |
| --- | --- |
| 工作区个人盘 `~` | Longhorn RWX，按本人 Coder UUID 绑定。代码、依赖与训练产物在这里。同一账号的工作区共享，停机保留 |
| 网盘个人文件和 Documents | NAS 上的 Nextcloud 个人目录，默认各人独立，工作区不挂载该目录 |
| 网盘“我的实验文件”与工作区 `/exchange` | 上述三个账号各有独立的 10 GiB 交换盘，两端是同一份文件，删除会同步，CPU 停机仍能在网盘访问 |
| 公共数据集和模型 | 从网盘上传文件或文件夹，自动发布到 NAS，同名拒绝覆盖。授权的工作区和训练任务按实际卷权限只读访问 `/datasets` 与 `/models`。网盘权限和计算端授权分开 |
| [论文归档](https://cloud.lab.apple1ab.site/apps/lab_papers/) | 仅在网盘办理。作者可保存草稿、上传材料、送审和在导师决定前撤回。通过和归档后的版本只读。导师审核，管理员按年份归档到 NAS |

- 学生仅查看自己的论文。r22a、r22b 暂时绑定 r45-teacher，r8-admin 为平台管理员。归档写入、并发撤回、材料和导出在隔离环境通过。现网未代学生写入或审批。首次正式回执和独立备份仍需实际业务记录核验。
- [论文与资料库](reports/COORDINATOR-R59-CLOUD.md) · [网盘顶栏](reports/COORDINATOR-R61-CLOUD-NAV.md) · [保存和撤回](reports/COORDINATOR-R48-LIVE.md) · [交换盘推广](reports/COORDINATOR-R50-ROLLOUT-20.md)。NAS 统一 UID 99 的限制仍在，工作区不直挂整个 NAS。新账号要单独核对工作区额度、公共卷、训练范围、交换盘及导师映射。停用身份后仍需跟踪停写、挂载清退与回收。

## 现网和维护

- .205 是 lab-control-01，承载 Kubernetes 控制面、etcd、Runtime、DNS、证书管理、兼容入口及发布和归档任务。.206 是 lab-control-02，承载正式网关、门户、Coder、Keycloak、Policy、Nextcloud 及数据库。02 保持普通调度关闭。.210、.211 各两张 T4，.201 是外部 NAS。[迁移](reports/CONTROL-02-STAGE.md) · [网关与路由](reports/CONTROL-02-EDGE.md)
- 正式入口指向 .206。LAN 及四节点复核通过。02 为 Tailscale 的 192.168.1.0/24 主路由。01 默认不接收同段路由，绑定其 Tailscale 地址访问 .206 超时。没有更改路由，也没有从校外客户机复测。
- 现用门户 `portal-r69-993ac4d25888`，Policy `8f6ed23e`，Runtime `f22fb889`。活跃 CPU 和 T4 模板为 `6eb57ab3` 与 `7697f150`，个人镜像专版 `d0067b25`。按用户决定暂停启动调优，R63 候选未启用。历史耗时见[工作区实测](reports/COORDINATOR-R62-PORTAL.md)。
- 正式核验入口为 `scripts/operations/r70/inventory.py --verify`、`scripts/operations/r69/inputs.py --verify`、`scripts/operations/r69/publish.py --verify` 和 `scripts/operations/r61/header.py verify`。按涉及的组件选用，避免连续运行触发 Coder 登录限流。旧版回退路径仅适用于对应版本。
- 个人盘与交换盘共用 Longhorn 增量日备，分别 02:05、02:35，均保留最近 7 点。已核对 4 块个人盘和 3 块交换盘的日备时间。网盘沿用独立应用备份流程。NAS 存在共同故障风险。[个人盘恢复](reports/COORDINATOR-R49-HOME.md) · [保留与交换盘恢复](reports/COORDINATOR-R50-PILOT-16.md) · [三库与 etcd](reports/CONTROL-02-BACKUP.md)
- [Coder 只读访问](reports/CODER-READ-RENEW.md)已自动续期，工作区接口 200。[四台主机的临时维护通道](reports/COORDINATOR-R57-MAINTENANCE.md)已收到四份关闭回执，复查均为离线。
