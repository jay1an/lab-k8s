# R16G：把开通、挂载、同步、重试接成实际流程

> 本轮已验收。后续使用 [R16H收口安排](ROUND16H-SSD-CLOSEOUT.md)：原W1/W2/W3现在同步，W4暂停，实际开通/同步可回报后再发W5。下文保留本轮原分工。

**沿用原五个worker，五份提示词可同时发送，不新开worker。** 先读 [R16F统筹验收](../../reports/COORDINATOR-R16F-REVIEW.md)。上轮三项修复、旧GPU问题关闭，不重开；本轮只补已复现缺口和未完成业务，不做重复SHA/认证/Home矩阵。

| worker | 立即进行 | 仅需等待的内容 |
| --- | --- | --- |
| [W1](R16G-W1-storage.md) | 修6个执行/恢复/系统盘目标，接可运行任务循环 | 客户端最终联调等W2内部小提交，不等调度/UI/现场 |
| [W2](R16G-W2-policy.md) | 先修真实DTO/任务语义，交完整内部契约和可请求的小ref；继续预算/身份/调度/挂载生产者 | 不等W1宿主安装；用已知事实/合成能力回报；API/内部契约由W2负责 |
| [W3](R16G-W3-runtime.md) | 先修SSD守卫实际依赖，保留已过身份规则 | desired-state/controller/Decision及真helper挂载只等W2内部小提交 |
| [W4](R16G-W4-portal.md) | 先修管理员静默停刷与跨用户草稿 | 真实DTO/开通重试联调等W2对应小ref，不等SSD/root |
| [W5](R16G-W5-qa.md) | 原ref复核缺口，随各小ref逐项复验 | 完整链只等W1/W2实际代码及W3/W4消费，不等真实NAS |

W2应先交小提交供别人开工，然后继续本轮实现；**不能再以“第一版/已交契约/等W1提供API/缺root”结束业务实现**。W1/W3/W4先做独立小修也继续后续任务，不把小提交当整轮完成。确有外部输入缺失应写清具体字段/所有者，并完成其余授权代码。

## 这一轮必须统一的交接

1. 内部API沿用W2现有`/internal/v1/storage/ssd/tasks/...`，W1对齐；只用internal listener/storage角色，不从浏览器获取服务凭据。
2. 一个实际task样例必须含执行所需owner、操作、节点/挂载UUID、统一UID/GID及独立project登记、容量粒度/inode、配置revision、lease/attempt/到期、受管空间/导出与备份能力引用。平台/节点固定配置解析路径，拒绝用户输入任意路径；W1不用自行猜表字段或身份。
3. 状态与单位统一：W1内部completed→API READY等需显式适配；W1用MiB而API用bytes，统一粒度/换算，预算与真实读回一致；READY不是只凭一个正数。长任务有续租/fencing，配置变更不被旧任务覆盖。
4. 实际公开sync-settings返回active_task或明确null；任务请求/完成时间映射明确，初始NOT_CONFIGURED字段与schema、前端类型一致。公开响应不暴露内部lease/token。开通/重试按钮使用实际存在的路由。
5. W2输出可信SSD到desired-state、admit/helper，W3消费到Controller/Decision与/work PVC；不能只让fixture helper输出字段。空间Ready需后端/权限/卷绑定证据，普通Pod不获任意NFS RPC/hostPath权限。

本轮完成的证据应是：真实Policy handler/进程＋随机PG → W1客户端/任务循环＋自有临时文件/受保护假内核 → 真实回报 → 原生helper/模板/Runtime消费者 → 门户真实JSON状态。配额/NFS用fake必须注明；**真实EDQUOT/跨节点/系统盘掉挂/NAS网络隔离仍由统筹联合验收**。

只用`/data`数据SSD，系统盘排除；[两compute事实](../SSD-COMPUTE-FACTS-R16.md)已经给出，不重复索要。同一用户多workspace共享、stop/delete保留，Scratch正数停用/0兼容，Home/旧数据和用户验收workspace保留。所有worker无root/SSH/kubectl/真实库/Secret/private/现场写/镜像导入/下载部署权限；随机PG finally DROP，不自行新增或消息任务。缓存/大陆镜像优先、代理最后、共享5MB/s队列规则保持，无新下载需要时不下载。
