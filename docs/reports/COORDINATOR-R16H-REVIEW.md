# R16H验收：执行核可处理任务，回报/状态/隔离仍需修

2026-11-20（Asia/Singapore）。实读W1 0554f87、W2 74e86a8（产品cd29b9c）、W3 f3179a5及用户提交的W5-R16H。W4本轮暂停，无新报告预期。新归档`target/review-r16h/coordinator-9787041e`；未改worker产品/未跟踪文件，未合产品/现场读写/root/新下载/部署。合成测试中的固定2026-11-13时钟不是现场采集时间。

## 接受的进展

W5提供真实API建task→W1执行核的证据，provision可得到READY结果；原RealMount入口/专用根正负例和W3 Home+SSD额度投影已通过，按干净指定ref范围接受，不重做旧局部/认证/Home/GPU/SHA矩阵。W2新增了backend预算、Execution、renew、两阶段字段、SSD生产者与调度入口，已不再完全缺模块；实际业务语义仍需下面的消费者验证。W3原绑定正例与单owner单卷也接受，不能据此推定全部绑定证据已校验。

## 已独立复现的阻塞

### W1/W2回报与两阶段状态

- 重跑W5真实handler＋随机PG＋W1 Client/Runner/Executor：执行结果READY，原client.report HTTP400；诊断性增加owner并把对象转成字符串后200，但space直接READY、backend_ready=false、binding_ready=false，revision从1到2；runtime binding回报又降成PROVISIONING。未到合法完整READY，手动备份整链仍未执行。
- 单独用**含owner_id的结构化backend_evidence对象**回报仍400，说明本次400直接来自W2把对象定义成string的JSON解码错误。W1遗漏owner_id违反定稿协议，但当前W2对缺owner仍有兼容放行，不能把它当已由server必填校验。W5“转成JSON字符串”仅用于诊断，不作为正式修法：**证据定为类型化JSON对象**。
- 源码ReportSSDTask没有落实backend_evidence的两阶段更新，仍统一置空间READY/增加配置revision、sync也要求effective_bytes。W2报告“带evidence后PROVISIONING”的描述与该ref实际执行不符，须修执行路径，不能只改报告/测试数据。
- W1 renew方法未带owner_id，runner未调用续租；方法存在不等于长备份已续租。sync结果格式解析/提交语义仍待实现，现阶段不声称NAS备份通过。

### W2新两项业务目标（实际公开HTTP/随机PG）

1. 同一个数据后端接受两个不同owner后，实际两行UID均10001、project均100001。当前把node/backend的固定UID/project复制给所有space，无法实现逐用户文件隔离和独立硬限额。身份属于owner，project属于filesystem+owner；不能为每用户复制整盘容量来绕过这个错误。DesiredState/admit还直接投影backend共用nfs_path，必须改成登记的本人目录，并与W1实际目录相同。
2. backend总64MiB、已有个人空间32MiB，扩容96MiB仍HTTP200。条件UPDATE受容量约束影响0行后未检查RowsAffected，空间目标与新任务照常写入；预算未承诺却接受超额扩容。必须失败回滚，不能仅限制首次分配。

[三个API消费者目标](../../scripts/review/fixtures/r16h-policy-isolation_test.go.txt)均失败；[W5实际链fixture](../../scripts/review/fixtures/r16h-w5-real-flow_test.go.txt)同样失败。所有库finally DROP成功，无真实库/SSD。

### W3绑定证据与写前归属

直接调用实际controller读fake Kube API的完整PV/PVC，合法正例通过，但三个负例都报告ready=true：PVC实际容量不足、PV NFS share为foreign目录、PV claimRef UID与当前PVC实例不一致。当前只检查owner标签、volumeName和Bound，尚未验证足够的存储绑定证据。

另一个完整Reconcile目标：已有PV owner为别人，其余不可变源字段匹配预期，控制器仍force-apply目标对象后才检查归属。测试记录到了PV写请求且无拒绝错误；尚未做到“外来对象不接管”。这里只是fake API上的请求证据，没有实际修改集群PV。

[实际绑定/写前归属目标](../../scripts/review/fixtures/r16h-binding-proof_test.go.txt)：合法1过、上述4负例失败。源码对照还显示W2 Decide的ssd缺owner_id及ready/status，不能仅有claim就认为W3身份准入可消费；此项列接线待验，不计为额外现场/整链失败。

## 收口要求

补充已写入 [统一协议类型与验证](../coordination/SSD-TASK-WIRE-R16H.md)：backend_evidence是对象；新SSD没有旧无证据直接Ready的兼容需求；节点预算与个人身份/目录分开；绑定必须有实际容量、来源、实例UID证据并先验归属再写。只更新新SSD不合理旧测试为正确两阶段目标，Home/CPU/身份等已发布接口兼容保持。

[R16I提示词与顺序](../coordination/workers/ROUND16I-SSD-VALIDATION.md)：原W1/W2/W3现在同步修，字段已定不再互等；原W4保持关闭。W1/W2首个未经诊断改包的实际开通/绑定/一次sync成功后，再发W5增量整链提示词。不要仅让Python退出0、task READY或mock Bound作为通过，须断言空间标志/身份/预算/原文件恢复。

不需要用户先sudo试半成品。只/data SSD/系统盘排除，真实内核EDQUOT、NFS、跨节点/Pod直RPC隔离、真实NAS恢复和网页仍在联合验收，原Home/用户workspace保留。证据：自有归档refs.json、policy-review.log及上述fixtures；Runtime目标输出在本轮工具记录，可按fixture复现。
