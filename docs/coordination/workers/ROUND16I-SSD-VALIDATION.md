# R16I：修真实回报、状态与用户/卷隔离

> 本轮已验收，W3本轮目标通过。后续按 [R16J两服务联合测试安排](ROUND16J-NATIVE-SMOKE.md)：只原W1/W2现在同步，W3/W4暂停，完整流程可运行后再发W5。下文保留原分工。

**原W1/W2/W3三份现在可以同时发送，原W4仍暂停，不新增worker。** 原W5先不重跑局部，等第一条未经诊断改包的实际开通/绑定/同步可成功后，再发末尾完整链提示词。

先读绝对路径：`/home/jay1an/coder/development/docs/reports/COORDINATOR-R16H-REVIEW.md`、`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`（含2026-11-20类型/验证补充）。字段与职责已定，不各自设计第二份。

| 原worker | 现在做 | 依赖 |
| --- | --- | --- |
| [W1](R16I-W1-report-lease.md) | report/renew带owner，结构化证据、实际续租，profile/NAS结果 | 不等W2即可补payload；真实对接等其typed report小ref |
| [W2](R16I-W2-state-isolation.md) | 类型化回报与严格两阶段；逐用户身份/目录；扩容预算；sync独立结果与完整producer | 不等root或真实NAS，先同协议可运行小提交给W1/W3，然后继续业务 |
| [W3](R16I-W3-binding-ownership.md) | get-before-write归属保护；实际容量/来源/实例UID/claimRef绑定校验与报告 | 可以独立写Kube消费者；binding-status证据DTO与W2小ref对齐 |
| [W5，**稍后再发**](R16I-W5-original-client-flow.md) | 原生Client/Runner→后端证据→实际Runtime绑定→空间Ready→真临时文件备份恢复 | 前置为W1/W2真实回报不再400、W3有完整观测；不手改请求体制造成功 |

W4当前界面/已关闭旧修复不返工，完整后端后由统筹做真实页面联调。W5局部正例/RealMount/额度成果保留；新消费者补测必须断言实际状态/文件/身份，而非只退出0。新SSD尚未上线，不需要为错误旧测试保留无证据直接Ready分支，Home/CPU/身份等已发布行为保持。

只代码、自有临时文件/随机PG（finally DROP）/fake内核和Kube API，不root/SSH/kubectl/真实库/Secret/private/用户目录/导入或部署；不要把本机合成进程/新随机库误称“现场”而跳过必要联调。系统盘排除、只/data SSD，原Home/workspace保留；真实quota/NFS/Pod直RPC/跨节点/NAS由后续联合验收。无必要不下载，缓存/大陆镜像优先与5MB/s共享队列保持。未自动消息或启动任何worker。
