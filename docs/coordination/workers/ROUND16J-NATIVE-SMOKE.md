# R16J 两个服务先通过原生联合测试

本轮结果已收，下面为历史派工；**当前只发原 W2，随后再 W5**，以 [R16J 验收](../../reports/COORDINATOR-R16J-REVIEW.md) 和 [R16K 当前顺序](ROUND16K-POLICY-CLOSURE.md) 为准。W1 report 已通过，不再重派同一任务。

**现在只给原W1、W2两份提示词，同时发送。** W3本轮已复验的写前归属/绑定/额度目标通过，暂停新实现；W4保持暂停。不新开worker，不自动消息。

| 原worker | 当前交付 | 依赖与顺序 |
| --- | --- | --- |
| [W1](R16J-W1-native-report.md) | 真实SSDClient.report修正、原生报文通过共享入口 | 可立即修方法；W2新解析器小ref到后，用双方已提交ref联合跑 |
| [W2](R16J-W2-observed-evidence.md) | 接收实际读回、正确派个人身份、绑定证据和sync结果完整保存 | 形状已定，不等W1再发契约；先小ref供测试，随后继续所有剩余业务 |
| [W5，稍后再发](R16J-W5-full-flow.md) | 完整原生开通/Runtime绑定/sync恢复与失败重试 | 共享门槛全绿，且binding与sync结果已实际实现后再启动；不止看门槛退出0 |

共同协议：中央`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`，证据唯一形状为`docs/coordination/evidence/R16J/backend-report.example.json`，完全照W1现有实际读回字段，不再各造名字/手填verified。

**两边交付前都运行同一个入口**，把下面ref换成自己的最新已提交版本及对方明确的小ref：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --storage-ref <W1提交> --policy-ref <W2提交>
```

脚本只归档指定提交到新target，用缓存工具和既有回环合成PG新建/最终DROP自己的随机库，不改worker源码，不访问真实服务或需要sudo。实际handler/新随机库属于已授权本机验证；不再用旧review目录源码定位“最新接口”。失败读输出目录里的client.log/flow.log继续修，不以各自fake HTTP通过结束。

门槛要求：实际客户端不丢/篡改身份，原生provision回报成功后空间PROVISIONING（backend true、binding false、配置代次不变），真实读取证据可被消费，两个已独立登记用户的任务携各自UID/project。**门槛通过只是基本接线通过**；W2还需完成严格binding-status接收和sync结果持久化，W5再验完整空间Ready/备份与恢复。

本轮只/data SSD、保系统盘/旧Home/用户workspace；所有worker只自有合成数据/随机PG/fake内核，不root/SSH/kubectl/真实库/Secret/private/导入或部署，不重复旧认证/Home/GPU/SHA。真实初建异步/中断恢复、扩容及网络隔离在完整链和后续联合中验证，不提前宣布生命周期全过。缓存/大陆镜像优先、代理最后与5MB/s规则保持，无必要不下载。
