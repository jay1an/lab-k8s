# R16H发送顺序：三人现在，一人联调时，W4暂不派

> 本轮已验收，后续使用 [R16I严格状态/隔离安排](ROUND16I-SSD-VALIDATION.md)。原W1/W2/W3继续，W4暂停，W5等原生流程成功再验；下文保留原分工。

已读 [R16G统筹验收](../../reports/COORDINATOR-R16G-REVIEW.md)。旧六/五/守卫/管理员局部修复按证据接受，剩余问题集中在实际接线与RealMount路径。**不再五人同时重修旧项目，不新增worker。**

| 发送时机 | 原worker与提示词 | 依赖 |
| --- | --- | --- |
| **现在三份一起发** | [W1](R16H-W1-executor-wire.md)、[W2](R16H-W2-business-wire.md)、[W3](R16H-W3-volume-wire.md) | 统筹已定字段/状态/职责，三人据此直接编码；各自独立修复无需等待 |
| W2交同协议可运行小ref后 | W1/W3继续最终真实HTTP对接 | 只等小ref，不等W2所有调度/UI/现场工作；小提交后W2继续业务，不结束停在契约 |
| W1/W2已能真实开通和手动同步回报，W3可提供绑定观测小ref后 | **再发送** [W5完整链提示词](R16H-W5-real-flow.md) | 从实际API创建任务，不再SQL只seed一个缺字段任务；先验真正组件链，再按需页面 |
| 本轮暂不发送 | **W4修复关闭，暂停派工** | 等后端完整后由统筹安排真实JSON/浏览器联调，不提前返工页面 |

**字段已由统筹决定**：[统一任务协议与两阶段Ready](../SSD-TASK-WIRE-R16H.md)，绝对路径`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`。worker原分支可能没有最新中央文档，应直接读此绝对路径，不以本分支找不到报告为输入缺失。未自动消息或创建任何worker。

所有任务仅自有合成代码/临时目录/随机PG（finally DROP）/fake内核，不root、SSH/kubectl（含只读）、真实库/Secret/private/用户目录、镜像导入/部署。只/data对应SSD，保留系统盘、Home及验收workspace；compute盘点已给出，不重复索取。真实配额/NFS/网络隔离另联合。缓存/大陆镜像优先、代理最后、5MB/s共享队列保持，无必要不下载。
