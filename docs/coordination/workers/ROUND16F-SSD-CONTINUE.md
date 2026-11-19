# R16F：完成实现，不停在阶段1

> 本轮交付已验收，旧三个修复目标关闭。下一步使用 [R16G实际流程提示词](ROUND16G-SSD-FLOW.md)，下文保留本轮原始分工。

**原W1/W2/W3/W4/W5五份提示词可同时发送，不新开worker。** 读 `docs/reports/COORDINATOR-R16-REVIEW.md`。旧external问题关闭，CUDA旧制品保留；本轮重点是此前尚未完成的SSD功能和两个实际消费者小修。

**现场事实已由用户补齐**：先读 [两compute盘点与系统盘保护](../SSD-COMPUTE-FACTS-R16.md)。只用/data对应的SSD，排除系统盘；实际容量已到，quota/NFS仍unknown，eno1均千兆。按节点/挂载点/UUID核验，/data掉挂不得回退根盘；不代表已授权安装。无需重开任务，按新增事实继续原R16F实现。

| worker | 立即做 | 真正依赖 |
| --- | --- | --- |
| [W1](R16F-W1-executor.md) | SSD执行模块＋真实临时文件备份/恢复＋假受保护后端测试 | 不等compute事实/root；任务客户端等W2内部小契约，不等其整个后端 |
| [W2](R16F-W2-backend.md) | 校准公开nullable语义，先内部契约，完成migrations/真实HTTP/任务/容量与同步调度 | 不等W1宿主安装；合成节点/安全执行回报用于本机验证 |
| [W3](R16F-W3-consumer.md) | 先修有效身份继承；模板/desired-state挂载消费者 | 前者独立；后者等W2内部小契约，不等整轮实现/现场NFS |
| [W4](R16F-W4-interaction.md) | 先修首次同步按钮、快照文案与长任务刷新；补管理员/状态交互 | 不等真实SSD；最终DTO以W2实际HTTP对齐 |
| [W5](R16F-W5-qa.md) | 先复现新3目标，再随小提交验实际消费者 | 每部分只等对应ref；W2真实API与W1执行回报联调不等现场 |

小提交用于交接，交完应继续约定实现，不能以“待用户反馈/下游/宿主配额”结束整个任务。无法执行的root/NFS内核项目列联合待办；代码、可运行进程和本机目标需完成。磁盘事实已由用户回传；内核配额/NFS未验证不作为W1/W2停止本机编码的前置。

沿用原worktree/分支，独立提交，新接口不破坏既有Home/CPU/GPU/身份，不重seed或重放旧部署包。所有worker不root/SSH/kubectl（含只读）/真实库/Secret/private/用户目录/导入/部署；只自有合成进程、随机PG（finally DROP）和已缓存工具。下载仍缓存/大陆镜像优先，代理最后，单队列5MB/s；不做重复大SHA。统筹未自动创建或消息任何任务。
