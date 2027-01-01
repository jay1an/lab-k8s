# 当前状态

2027 年 1 月 2 日，UTC+8。稳定源码 `v1.1.0`。中央工作树 `/home/jay1an/coder/development`，集成分支 `integration/review-round6-closeout`。使用[发布清单与兼容条件](../scripts/operations/releases/README.md)与[巡检](../scripts/operations/README.md)核对现网。历史变更从 Git 和[早期记录](coordination/history/STATUS-before-r34j.md)查阅。

[学生指南](STUDENT.md) · [接手指南](operations/HANDOVER.md) · [值班手册](operations/RUNBOOK.md) · [本次验收](reports/COORDINATOR-R290-REVIEW.md) · [工程复查](reports/COORDINATOR-R284-ASSESSMENT.md) · [控制面复查](reports/COORDINATOR-R266-REVIEW.md#控制面实测) · [R80 至 R89](reports/COORDINATOR-R87-REVIEW.md)

## 已上线

后端组合 `r289`。门户 `portal-r289-b267b3ea5e21`，Runtime R289、[资源读取](../services/resource-accounting/README.md) R130、Policy R289a、账号后台 R99、数据库 0050、网盘目录选择 R281、论文应用 R267、其余网盘扩展 R87。现场巡检覆盖[工作区模板、镜像和公共卷授权](../deploy/workspace-templates/README.md)、[服务器和数据库目录余量](operations/RUNBOOK.md#服务器或数据库目录余量不足)、[网络管理和发布缓存](operations/RUNBOOK.md#网络管理组件内存告警和发布缓存)、[账号与磁盘归属](operations/RUNBOOK.md#账号与磁盘归属异常)和[学生权限办理结果](operations/RUNBOOK.md#账号开通一直没有完成)。此前三名学生的网盘挂载授权仍保留。

| 操作 | 现况 |
| --- | --- |
| [管理员建号](https://coder.lab.apple1ab.site/lab/admin/users) | 选择师生，填写账号、初始密码，姓名可[后补或更正](operations/RUNBOOK.md#师生账号管理)，送审和审核前需填好。首次登录本人改密，无需邮箱。[门户](https://coder.lab.apple1ab.site/lab/)、[Coder](https://coder.lab.apple1ab.site/) 和 [Nextcloud](https://cloud.lab.apple1ab.site/) 共用 Keycloak。首次进门户关联账号，首次进网盘关联文件 |
| [资源模板与 GPU 积分](design/GPU-CREDITS.md) | 成员等级已退出准入和编辑。管理员可用模板建号、预览差异、套用或停用。学生可在总览查用量。工作区和独立训练合计，T4 每卡小时 1 分，初始模拟值 60 分/月。余额不影响用卡权限或调度 |
| [管理员 GPU 用量](https://coder.lab.apple1ab.site/lab/admin/gpu) | 查看逐卡负载、显存、分配和排队。月报可只看学生、排除验收账号、查个人明细。数据起点与超额口径见[用量说明](design/GPU-CREDITS.md#管理员看用量) |
| [GPU 历史趋势](https://coder.lab.apple1ab.site/lab/admin/gpu?view=history) | 12 月 31 日 01:19:40 起记录。管理员可按小时、天、周、月查看利用率和分配率，按人核对工作区和训练的[持续低负载](design/GPU-CREDITS.md#何时联系使用人)。不自动停机，不参与积分结算 |
| [配置学生](../scripts/operations/r79/README.md) | 可一并选择用卡权限、10 GiB 实验盘、独立项目目录和导师。调整额度时[核对其他人的修改](operations/RUNBOOK.md#两人同时编辑了同一成员)。办理毕业会检查运行中工作、磁盘任务和[论文](reports/R80-PAPERS.md)。停用后保留原盘、文件与归档 |
| [工作区](https://coder.lab.apple1ab.site/lab/workspaces/new) | [环境目录](STUDENT.md#查看版本和自定义环境)可查预装组件、导入依赖清单并生成手动安装命令。可选 JupyterLab、VS Code 和交互式 T4 PyTorch，支持 [pip](reports/COORDINATOR-R54-ONLINE.md) 和[公网 IPv4 TCP 80、443](reports/COORDINATOR-R74-WEB.md)。新建标准 GPU 工作区可按所选卡数申请差额，默认 2 小时自动停止。卡长时间闲置且归还能帮助他人开跑时提醒本人。已有工作区保留原模板和设置 |
| [独立训练](https://coder.lab.apple1ab.site/lab/training) | [新建任务](STUDENT.md#运行自己的脚本)可选单个脚本或带子目录的项目，保留手填路径和命令。项目与只读数据可分盘。入门开发默认单卡最多 8 小时，日常科研默认工作区和训练共用 1 张，可由管理员调整。[分别申请](STUDENT.md#用两张卡训练)工作区和单次训练，总览显示待审和可用额度。每人同时一项训练，可选单卡、同机双卡或[双机四卡](STUDENT.md#双机四卡与模型分片)，可下载 DDP 和 FSDP 分片示例。[排队详情](reports/COORDINATOR-R289-REVIEW.md)显示资源缺口和期限。单次授权在派发时使用。单次授权提交前核对项目、命令和环境，示例与当前项目的草稿分开。任务列表支持本地搜索、返回定位、网盘结果直达和[整理已结束任务的文件](STUDENT.md#清理训练文件)。审批和回收见[用卡规则](reports/R81-GPU.md) |
| [继续训练](STUDENT.md#继续训练) | 在已结束的任务中选择原任务，自动查找会跳过项目原有文件。可手填断点，分片须选[完整目录](reports/COORDINATOR-R286-REVIEW.md)。按原环境、卡数、启动方式和输入运行，另存结果，单次授权需重新申请。支持内置示例和可恢复进度的自定义项目 |
| [个人磁盘](https://coder.lab.apple1ab.site/lab/storage) | “我的项目”对应 `~/projects`，“训练结果”只读显示 `~/LabRuns/<任务编号>/project`。两者[可以独立于实验盘开通](reports/R82-STORAGE.md)，工作区停机后仍可访问。“我的实验文件”和 `/exchange` 共用另一块卷，停用后重开要核对原卷。停机后仍有挂载的盘会更新[用量和余量](operations/RUNBOOK.md#个人盘和实验盘用量)。未开通两种同步目录时可从个人磁盘[进入工作区传文件](STUDENT.md#从电脑上传代码取回训练结果)。网盘 Documents 是 NAS 上个人目录 |
| [论文归档](https://cloud.lab.apple1ab.site/apps/user_oidc/login/1?redirectUrl=%2Fapps%2Flab_papers%2F) | 只在网盘办理。PDF 可在当前页翻阅或下载原件。[混合上传可核对分类](STUDENT.md#论文送审)。待审时可撤回。退回后可保存修改、重新提交或结束本次送审。复审先对照意见和修改。通过后只读，自动按年送交 NAS，核实回执后才显示已归档 |
| [公共资料](reports/COORDINATOR-R59-CLOUD.md) | datasets 和 models 通过网盘上传，后台在 NAS 发布，同名拒绝覆盖。计算端按授权只读。NAS 的 UID 99 映射限制仍在 |

## 集群与备份

- `.205` 负责控制面、etcd、Runtime、DNS、证书和部分后台任务。`.206` 负责正式网关、Tailscale 子网路由、门户、Coder、Keycloak、Policy、Resources、Nextcloud 和服务数据库，普通调度有意关闭。`.210`、`.211` 各有两张 T4。`.201` 是外部 NAS。[网站与主机](operations/HANDOVER.md#从网址找到实际进程) · [现场复查](reports/COORDINATOR-R263-ASSESSMENT.md) · [网关和路由](reports/CONTROL-02-EDGE.md)
- 02 的[平台数据库](operations/RUNBOOK.md#平台数据库维护)每 5 秒检查登录和可写状态。[隔离恢复](operations/CONTROL-02-RECOVERY.md)已从空目录验证网关、统一登录、平台三库和网盘读写。网盘使用临时加密导出。换机、断电和自动接管未演练。
- 01 将离线构建和回退程序放在[独立数据盘](operations/RUNBOOK.md#01-构建与恢复)。Policy 和 Runtime 各保留当前及最近三份旧部署模板。[门户历史脚本和样式](operations/RUNBOOK.md#门户历史页面与回退)以压缩形式存放，旧页面仍可加载。NAS 只提供文件存储，权限和容量策略由平台及相应应用管理。
- [资源页](https://coder.lab.apple1ab.site/lab/resources)逐节点展示驱动与 CUDA 支持上限。两台均为驱动 `580.178.04`，支持至 CUDA 13.0。实际训练使用 PyTorch `2.7.1+cu128`、CUDA 12.8、cuDNN 9.7.1。详见[硬件契约](../contracts/training-hardware.md)。
- [个人盘](reports/COORDINATOR-R49-HOME.md)和[实验盘](reports/COORDINATOR-R50-PILOT-16.md)沿用 Longhorn 增量日备，02:05 和 02:35 执行，各保留 7 点。最近一次检查 10/10 块有近期备份，6/6 份个人盘回执正常。Runtime 每分钟核对[个人盘副本位置](operations/RUNBOOK.md#个人盘副本位置过期)，6/6 已更新，01 的旧上报服务已停用。[平台三库和 etcd](reports/CONTROL-02-BACKUP.md)及网盘另有备份。NAS 仍是共同故障点。
- [工作区读取凭据](reports/CODER-READ-RENEW.md)每小时检查，到期前 48 小时自动续期。个人文件服务用[独立证书](reports/R84-OPERATIONS.md)，巡检会提示到期，需要在空闲时续期。四台主机的[临时维护通道](reports/COORDINATOR-R57-MAINTENANCE.md)已关闭。控制面异常查看 [labctl control](operations/RUNBOOK.md)。

## 验收边界

- [师生试用](reports/COORDINATOR-R262-REVIEW.md)首轮建议在确认页“保存并退出”。现网通过审核会正式归档。断网时保留当前窗口，先点“重新核对”。意见仅保留在当前窗口，关闭前请复制未提交的文字。完整送审和恢复使用隔离网盘演练。
- [项目与数据](reports/COORDINATOR-R260-REVIEW.md)可分别选择。NAS 限已授权的 `/datasets` 和 `/models`。公共库挂载在两台计算机隔离实测，跨盘训练用验收账号和实验盘。磁盘余量按采样时间显示，完全卸载后只保留旧读数。扩招见[容量评估](reports/COORDINATOR-R257-ASSESSMENT.md#四扩招与维护)。
- 真实验收账号已跑通网盘选项目、单卡、同机双卡和双机四卡训练、分片保存与恢复、取回结果、取消和回收额度。[Qwen 微调基线](reports/COORDINATOR-R283-REVIEW.md)和[门户历史任务续训](reports/COORDINATOR-R290-REVIEW.md#双机四卡复查)已实测。第 48 步保存后取消，继续到第 96 步，最终权重与连续训练一致。自定义训练脚本需要自行保存和读取断点。[R79 独立测试学生](reports/COORDINATOR-R79-REVIEW.md)已毕业。新版首次开通、并行申请、论文与毕业互斥使用隔离服务验证。没有代师生提交、审核或毕业。
- [01 归档接收器](operations/RUNBOOK.md#01-归档接收器更新)和 [02 批量导出](operations/RUNBOOK.md#02-网盘论文导出程序更新)均已升级到 `bee18703886b`。已核对回退副本、定时收件、每日审计和 ZIP 导出。隔离送审、失败重试、归档和加密日备恢复通过。首篇正式论文取得回执并完成后续日备后，再[验证实际恢复](operations/RUNBOOK.md#复核正式论文的日备)。独立备份未验证。
- [门户退出](operations/RUNBOOK.md#门户退出后网盘仍能访问)经统一登录确认后，同时结束本次门户、Coder 和网盘会话。另一台设备独立登录仍然有效。已打开页面不会主动擦除旧内容。
- [校外接入](operations/STUDENT-ACCESS.md)尚无独立校外客户端实测。独立训练的联网策略未变。学生统一代理和[个人镜像新上传](reports/COORDINATOR-R57-LIVE.md)未开放。工作区启动提速按决定暂缓。
