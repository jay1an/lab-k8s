# 原W2：完成业务生产者，不能只交第一版

继续29218b3/6e582c2原分支，保留W5未跟踪QA；nullable旧目标关闭。先读`COORDINATOR-R16F-REVIEW.md`与`ROUND16G-SSD-FLOW.md`。本轮API/内部契约/预算/调度/挂载字段由你负责，**不把缺这些项目写为等待W1提供后端API**。

1. 中央`r16f-policy-consumers_test.go.txt`五目标先修：sync-settings实际输出活动task；sync失败不把独立SSD变FAILED/阻断重试；补公开/provision或与W4统一可执行的开通/重试流程；配置改代次时旧report409且不标新目标READY；从未保存settings的首次手动成功也持久化成功时间。排队/失败保旧成功时间，sync回报不能顺手改变空间硬额度。初始NOT_CONFIGURED的nullable/owner/updated字段与实际schema、前端类型一致，不只跑静态样例。
2. **马上交真实内部协议小提交与可运行HTTP样例**：固定已有storage前缀，W1拿到task需含完整安全执行输入（见ROUND16G），W3拿到desired-state/admit/helper字段样例。revision绑定不可变目标，lease/attempt/状态和错误映射明确；长备份需续租/延长方案，不是5分钟一过重领还继续发布。交后继续本轮余下实现，不结束等待。
3. 完成可信节点/挂载/UUID/容量预算与非超卖事务，同人多workspace仅承诺一份；当前空闲1670/869GiB不是批准预算，未知/没预留不提供无限空间。统一UID/GID用既有登记，SSD project按filesystem登记，Home容量不复用。task按可信节点分派，用户不能填节点路径/UID/NAS目标；无后端quota/project/owner/export/卷绑定确认不Ready。
4. 完成定时同步调度并实际挂main，持久任务/单活动/关闭后不再排新任务、重启/重复/失败重试正确；NAS未配置或不可达如实Unavailable，不伪造last_success。可注入时钟做目标验证，不使用真实NAS/root作为本机开发前置。
5. 输出SSD到真实desired-state/admit/helper/Decision所需值；公开/me/ssd不代替可信内部输入。输出ssd_claim/ssd_ready或与W3一致的最终字段，owner/UID/claim/实际Ready匹配；无SSD旧CPU兼容。W3做Controller/模板消费者，你交生产者和真helper样例，不依赖fixture脚本冒充。
6. 用随机PG+实际HTTP复验五目标、两用户节点预算并发、任务重放/改代次/续租、自动调度开关，再与W1实际client/executor做claim→回报；与W3/W4按小ref联调。真实文件由W1自有临时目录，quota/NFS fake明确。别重复原GPU矩阵或改已过CPU/Home。

交`docs/reports/W2-R16G.md`，先内部小ref，再继续完成后端，列明确的未执行现场项。无真实库/Secret/SSH/kubectl/root/现场写/新worker/自动消息，随机库finally DROP。
