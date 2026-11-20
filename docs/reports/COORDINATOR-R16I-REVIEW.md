# SSD 原生回报与多用户任务验收

R16I，2026-11-20（新加坡）。W1 72cc051、W2 105a876（b4b4c8d/50b8c9e）、W3 8e8cc05报告已读。W4本轮暂停，W5尚未达到完整链前置，无新报告不算遗漏。本轮只用自有归档和随机PG，未合产品或变更集群、主机、个人文件/Home；输出在`target/review-r16i/coordinator-1aa2a2d3`。

## W3 本轮修复通过

独立执行6组目标（含绑定子用例）：合法绑定、缺对象不Ready、同owner单卷、容量不足/foreign share/旧claim实例拒绝、外来PV写前拒绝，以及Home+SSD实际额度投影全部通过。原R16H列出的W3缺陷关闭，暂不派新的产品修改。真实首次创建的异步绑定/中断恢复、扩容、重启和网络隔离仍须在完整流程中验收，此处不宣布全部生命周期已通过。

## W1 报告与实际方法不一致

实际`SSDClient.report`仍只验证task_id/attempt/lease_id/revision，构造body时没有owner_id，随后`body.update(payload)`仍接受相冲突的owner等字段。报告中的“必带owner/保护字段已拒绝”未在该方法实现。

直接调用实际方法、只截取最终发送body的两个目标都失败：缺owner、冲突owner未抛ClientError。[实际客户端用例](../../scripts/review/fixtures/r16i-client-envelope.py.txt)。renew已带owner且有实际循环调用，接受这部分进展；NAS生产目标当前只是配置中的mounted标记，不能代替后续实际挂载验证。

## 原生跨服务三个目标仍失败

全部由公开API创建任务，身份fixture仅登记受保护合成映射，不seed READY空间/任务。真实Python Client/Runner/Executor操作临时目录，Quota/NFS是明确fake。

1. 原生`runner.once()`处理实际task后，report返回409；服务端已经严格校验owner，W1原body缺owner导致失败。
2. 为单独定位接收器，诊断请求仅补权威身份、不改业务结果：W1实际发出project_readback/owner_readback/quota_readback/export_state，W2仍要求directory_project/export两个旧“verified”字符串，返回409。不能通过在测试里手填魔法字符串判开通成功。正式证据固定为W1已产生的结构化读回，见 [统一样例](../coordination/evidence/R16J/backend-report.example.json)。
3. 为两个owner预登记不同UID/project后，公开配置32/48MiB均成功，但第二用户claim.execution仍取backend的UID10000/project100000，而空间登记是UID10001/project100001。handleClaimSSDTask必须取space/identity的个人字段，不能只修表中身份却仍派错执行身份。

[原生接口用例](../../scripts/review/fixtures/r16i-native-contract_test.go.txt)三项失败。第二项仅用于定位服务端；它不是未经改包的开通通过证据。随机测试库finally DROP成功。

## W2 已修与仍未实现的项目

类型改为JSON对象、严格owner/配置代次、后端成功先PROVISIONING且不增加配置revision、超额扩容事务拒绝等进展接受；不再重开这些原目标。新身份表能拒绝第二个未登记用户，解决了“直接共享”底线，但仍不能把它当两个合法用户不同容量的完整功能。

首个未登记owner仍回退采用节点默认身份，这也不等于统一POSIX登记；后续应提供受保护登记入口，不默默认领backend UID。W2报告明确承认binding-status尚未消费W3实际evidence、sync备份元数据尚未完整持久化/核验。完整空间就绪、备份恢复及调度验收仍未通过。

## 共享测试入口和发送顺序

新增 [联合测试入口](../../scripts/review/run-ssd-native-smoke.py)，以明确的W1/W2提交归档运行，不改worker工作树，只访问既有回环合成PG并清理自身随机库、使用缓存工具。当前提交实跑结果为client/actual API两部分都非零，证据`target/review-ssd-native/run-071e6dbe/`。

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --storage-ref 72cc051 --policy-ref 105a876
```

下一轮只给原W1/W2两份提示词同时做，原W3/W4暂停新实现；两者以这个真实入口作为最低交付门槛，并继续完成绑定接收与sync结果，不把门槛通过当全部功能完成。[R16J提示词与依赖](../coordination/workers/ROUND16J-NATIVE-SMOKE.md)。W5仍在原生开通/绑定/手动同步可成功后再启动，验实际Controller与恢复文件；不再只验各自fake HTTP。

只/data SSD、系统盘排除与保数据边界保持。真实EDQUOT/NFS/跨节点/Pod直RPC隔离/NAS/网页为后续联合阶段，不让用户先sudo试未贯通代码。
