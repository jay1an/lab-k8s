# 当前状态

2026-12-26，UTC+8。中央工作树 `/home/jay1an/coder/development`，集成分支 `integration/review-round6-closeout`。以[发布记录](../scripts/operations/r71/versions.py)和[只读巡检](../scripts/operations/README.md)核对运行版本。早期状态可从 Git 历史和[旧记录](coordination/history/STATUS-before-r34j.md)查阅。

[学生使用指南](STUDENT.md) · [接手指南](operations/HANDOVER.md) · [值班手册](operations/RUNBOOK.md) · [R79 验收](reports/COORDINATOR-R79-REVIEW.md)

## 开发中

[R80 论文和毕业检查](reports/R80-PAPERS.md)已通过隔离联调，正式环境仍以已上线版本为准。
[R81 开发和训练用卡](reports/R81-GPU.md)已通过隔离授权、并发和门户浏览器验收。

[R82 项目目录与实验盘](reports/R82-STORAGE.md)已通过隔离 Nextcloud 读写、权限回收和部署模拟。

[R83 训练预检和可运行示例](reports/R83-TRAINING.md)与 [R84 训练排队和文件服务](reports/R84-OPERATIONS.md)通过隔离验收。

[R85 接手与维护](reports/R85-MAINTENANCE.md)和 [R86 角色与界面](reports/R86-USABILITY.md)通过本地验证，包含隔离账号开通、论文撤回与审核、管理员停用保护。

## 已上线

- 管理员在[用户与额度](https://coder.lab.apple1ab.site/lab/admin/users)选择学生或老师，填写账号和初始密码即可建号。姓名选填，首次登录时由本人改密，无需邮箱。“待进入门户”表示还未在门户完成关联。建号中断可从原记录继续，首次关联前会复核师生组。关联后自动显示对应的[师生入口](reports/COORDINATOR-R74-REVIEW.md)。旧账号调整或事后变更组见[值班手册](operations/RUNBOOK.md)。

- [门户](https://coder.lab.apple1ab.site/lab/)、[Coder](https://coder.lab.apple1ab.site/) 和 [Nextcloud](https://cloud.lab.apple1ab.site/)共用 Keycloak。[登录与跳转](reports/COORDINATOR-R66-ENTRY.md)已核对。未配置邮件，密码重置由管理员办理。
- 新建学生默认“入门开发”，可以改为“日常科研”或“暂不开通计算”。老师不占计算盘。可一起选 GPU 权限、10 GiB 实验盘、网盘项目和指导老师。管理员在“管理权限”中调整或办理毕业。工作区、训练或磁盘任务未结束时会拦截毕业，空闲后须重新确认。停用后保留原盘、网盘文件和已归档论文。旧账号保持原配置，见[账号维护](../scripts/operations/r79/README.md)。
- [基础环境](reports/COORDINATOR-R55-REVIEW.md)支持 JupyterLab、VS Code 和交互式 T4 PyTorch，可用 [pip 安装依赖](reports/COORDINATOR-R54-ONLINE.md)。[最新模板](reports/COORDINATOR-R79-TEMPLATES.md)已激活，`workspace-status` 在终端实时刷新，在 Notebook 显示一次用量。未强制重建旧工作区。[个人镜像](reports/COORDINATOR-R57-LIVE.md)仅保留验收账号的一份已审核 CPU 镜像，新上传关闭。
- [交互式工作区联网](reports/COORDINATOR-R74-WEB.md)已启用。CPU 和 GPU 工作区可以主动访问公网 IPv4 TCP 80、443。独立训练、既有内网规则和远程接入不变。[工作区流量](operations/RUNBOOK.md)每分钟采样，包含内网。未设置限速或学生统一代理。
- [下载代码和模型](https://coder.lab.apple1ab.site/lab/guide?topic=download)在浏览器生成工作区命令。GitHub 默认使用官方 ZIP，Hugging Face 和魔搭分别使用自己的客户端。验收账号试用的代理已撤回。
- [创建工作区](https://coder.lab.apple1ab.site/lab/workspaces/new)从申请或查看个人盘返回时，在当前标签页恢复参数。已有待审批申请可直接查看。可用卡数受单机余量、账号额度和模板限制，提交前重新核对。
- [独立 GPU 任务](https://coder.lab.apple1ab.site/lab/training)和“我的实验文件”保留 `r22a`、`r22b`、`r44qaabf396` 的原授权。新学生获得直接 T4 权限并完成同步后可提交独立任务，网盘入口随管理员选项开通。可从“我的项目”或“我的实验文件”选择项目和只读数据目录，也可从新版工作区运行 `lab train`。每人同时一项，可选 1 张或同机 2 张 T4，支持单进程和 torchrun 单机 DDP，与工作区共用额度。审批不占卡，任务完成后回收。见[临时授权](reports/COORDINATOR-R68-TRAINING.md)、[项目内输入](reports/COORDINATOR-R69-TRAINING.md)和[容量统计](reports/COORDINATOR-R70-CAPACITY.md)。
- 已开通独立训练的同学可以从[首次训练示例](https://coder.lab.apple1ab.site/lab/guide?topic=training)下载或复制 `train.py`。双卡示例 [train_ddp.py](../services/lab-runtime/internal/training/examples/train_ddp.py) 可在选卡后直接下载。无需准备数据。现网下载文件与临时 T4 任务测试的源码一致，训练和 CPU 重新加载权重均已验证。
- [论文归档](https://cloud.lab.apple1ab.site/apps/lab_papers/)仅在网盘办理。学生可保存草稿、按类别组织子目录、从网盘导入或移动材料，在审核决定前撤回。见[应用维护说明](../deploy/coder-candidate/r45/thesis/lab_papers/README.md)。导师通过后自动进入按年归档的队列，收到有效回执后显示已归档。管理员可代审。通过及归档版本只读。`r22a`、`r22b` 暂时绑定 `r45-teacher`，`r8-admin` 是平台管理员。见[保存与撤回](reports/COORDINATOR-R48-LIVE.md)、[论文与公共资料](reports/COORDINATOR-R59-CLOUD.md)。

## 集群和数据

- `.205` 负责控制面、etcd、Runtime、DNS、证书和部分后台任务。`.206` 负责正式网关、Tailscale 子网路由、门户、Coder、Keycloak、Policy、Resources、Nextcloud 和服务数据库，普通调度有意关闭。`.210`、`.211` 各有两张 T4。`.201` 是外部 NAS。见[迁移](reports/CONTROL-02-STAGE.md)及[网关和路由](reports/CONTROL-02-EDGE.md)。
- [集群资源](https://coder.lab.apple1ab.site/lab/resources)逐节点显示驱动、CUDA 支持上限和算力。两台计算节点的驱动均为 `580.178.04`，支持至 CUDA 13.0。训练镜像实测为 PyTorch `2.7.1+cu128`，运行时 CUDA 12.8，cuDNN 9.7.1。详见[硬件契约](../contracts/training-hardware.md)。
- [个人磁盘](https://coder.lab.apple1ab.site/lab/storage)可打开网盘“我的项目”和“训练结果”。获得项目目录权限的学生可在 `~/projects` 下新建目录、上传与更新代码，按任务只读下载 `~/LabRuns/<任务编号>/project/`。网盘不展示个人盘其他目录，过滤隐藏项、常见环境和缓存。工作区停机后仍可访问。新学生由门户按人配置，原三人的[挂载维护](../scripts/operations/r76/README.md)保留。
- [交换盘](reports/COORDINATOR-R50-ROLLOUT-20.md) `/exchange` 仍单独挂到网盘[我的实验文件](reports/COORDINATOR-R73-EXCHANGE.md)。Documents 是 NAS 上每个 Nextcloud 账号的个人目录。公共库自动发布到 NAS，同名拒绝覆盖，计算端按授权只读。NAS 的 UID 99 映射限制仍在。
- [个人盘](reports/COORDINATOR-R49-HOME.md)和[交换盘](reports/COORDINATOR-R50-PILOT-16.md)沿用 Longhorn 增量日备，分别于 02:05、02:35 执行，各保留 7 点。[试用师生](operations/RUNBOOK.md)已完成登录和绑定，原有 5 块个人盘和 3 块实验盘均有近期备份。R79 另有两块已卸载的测试卷，已入日备组，发布时待首备。[平台三库和 etcd](reports/CONTROL-02-BACKUP.md)及网盘另有备份。NAS 仍是共同故障点。
- [工作区读取凭据](reports/CODER-READ-RENEW.md)每小时检查，到期前 48 小时自动续期。[四台主机的临时维护通道](reports/COORDINATOR-R57-MAINTENANCE.md)已关闭。未向任何账号新增主机权限。
- 01 曾记录 etcd 慢同步和 API 短暂不就绪。使用 `labctl.py doctor` 查现况、`labctl.py control` 对比最近一小时和近一天日志及异常时间。本轮仍见应用请求延迟，最近一小时集中在定期压缩时段。未见慢同步、控制面重启或异常探针记录。联调和门户构建优先将临时文件写到数据盘。见[控制面排查](operations/RUNBOOK.md)。

## 验收边界

- 真实验收账号已跑通网盘选项目、单卡和同机双卡训练、取回结果和释放额度。R79 单独新建一名测试学生，实测首次改密、开盘、导师、工作区、训练、撤权和重新开通。毕业后复查旧会话失效和原卷保留。密码重置和异常恢复使用隔离服务。未对已有师生做变更测试。
- [实验文件上传提速](reports/COORDINATOR-R75-REVIEW.md)已扩至 r22a 和 r22b，三套个人网盘服务上限均为 1 核。验收账号个人盘已扩至 10 GiB，交换盘仍为 10 GiB。
- 02 是 `192.168.1.0/24` 主路由，01 默认不接受同段路由，从 01 绑定其 Tailscale 地址访问 02 超时。[校外接入方案](operations/STUDENT-ACCESS.md)仍在讨论，尚无独立校外客户端实测。
- 首篇正式论文的归档回执及独立备份仍待真实业务记录核验。没有代学生送审或审批。启动时间优化按用户决定暂停，R63 候选未启用。
