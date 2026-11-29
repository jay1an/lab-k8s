# 原W4 R29：移除独立SSD旧入口，统一管理员个人磁盘

沿用原树/分支，中央032d16f，R27文案/Jupyter已现场完成，不返工。保留未跟踪旧测试。
只Portal页面与相关定向验证；不改后端存储逻辑、模板、容量或用户文件。

读docs/coordination/PERSONAL-DISK-UI-R29.md。现在Longhorn个人Home本身就在计算节点SSD，
管理员仍无条件看到旧“SSD个人空间/与Home独立/开通重试”模块，造成重复开盘误解。

1. 管理成员页退出旧SSDSection的渲染/查询/写入口，只保留一份“个人磁盘”配置与展示。
   不删除旧API/表/目录/PVC、自动迁移/清理数据。现库ssd_spaces=0，不需要用“新建第二盘”修复。
   不因api.adminGetSSD函数存在就展示旧区。成员页/现有备份行为保持。
2. 统一Home容量、为成员配置Home等旧中文名为个人磁盘；沿用既有home_bytes输入和保存接口，
   不增加第二个容量输入/保存动作。保持目标/实际值区分与调整进度，运行中限制照后端。
3. HomeSection目前只要provision_task_id非空就显示“正在进行”，错误。用户B任务实际READY，
   ID只是历史记录。仅真正PROVISIONING显示处理中；READY隐藏进行中提示，必要的历史ID放
   诊断折叠而不当进行中；FAILED显示真实错误。submitted本地状态不能在READY后持续冒充处理中。
4. 管理员HomeCard按W2提供的home.disk_usage展示既有fresh/stale/未知及bar，不自行算用量或填0。
   total/used/available来自同一观测，不以标称容量减已用伪造可用；配置更新时间和采样时刻分开，
   不用刷新时刻给旧样本“续期”。缺记录确为未知，有0观测可显示0。
   W2接线完成前可用同成员接口的fixture结构先做；不新建数据接口。

定向验证READY+历史taskID无“正在进行”、PROVISIONING有进度、FAILED不假成功、旧SSD区及调用
消失、用量fresh/stale/无数据，原容量保存语义保持。只跑相关UI与构建必要检查，局部截图即可，
不整站重拍/旧矩阵/主题重设计。交小提交和docs/reports/W4-R29.md。
不部署/改密码/真实账号或集群/用户工作区启停，不新worker/自动消息。
与原W2同时开工，最终真实用量联调等W2响应；W1/W3/W5暂无新任务。
