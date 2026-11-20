# R16K 主路径复验通过，进入 W5 完整验收

2026-11-20（新加坡）。已读 W2 `76cc61e` 的 `W2-R16K.md`，产品 `6f74167`/`b5e980b`；独立归档 W1 `6821385`、W2 `76cc61e`、W3 `8e8cc05` 复跑共同入口。没有改 worker 工作树或合入产品，没有现场部署。

## 本轮通过

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --storage-ref 6821385 --policy-ref 76cc61e --runtime-ref 8e8cc05
```

证据目录：`target/review-ssd-native/run-813afeeb/`。客户端 2/2、接口/类型/容量 6/6 通过，没有 skip；自有随机库 CREATE/DROP 成功。

- 实际 Client report 包含受保护身份，原生后端开通回报保持两阶段状态。
- 两个已独立登记用户的任务使用各自 UID/project/个人路径；上轮身份错配关闭。
- W3 实际 Runtime Client 的嵌套 evidence 包络被接收，合法观察使 backend/binding 两 flag 齐备、空间 READY。
- 原生手动同步把真实临时文件发布到明确合成的备份目标，字符串备份代次、模式、文件数/字节数和完成时间写入随机 PG；本轮元数据写入目标通过。
- 33MiB+1B 在预算/目标下发前统一到 34MiB；上轮容量不规范问题关闭。

**接受 W2 本轮主路径修复，原四个阻塞点不再重派。** 共同测试只调用实际 Runtime Client，卷观察值是合成输入，尚未覆盖完整 Controller 的异步生命周期；quota/NFS 仍为明确 fake，不是实盘通过。

## 下一阶段需要验清的边界

1. W2 增加可选 backend_id/node 的 claim 过滤，但 W1 现有实际客户端仍只发送 worker_id；不传范围的 SQL 仍可领取全范围任务。不能写成多节点任务分派已接通。W5 应以两个后端运行原客户端复现，并分别区分 API 过滤能力与真实循环的行为。
2. `ReportSSDTask` 已保存生产者 completed_at，但 `ssd_sync_settings.last_success_at` 仍写接收端 now。当前主路径测试的合成时钟令两值相等，不能据此证明延迟回报时仍显示实际完成时间。W5 用不同的完成/接收时间和失败后保留目标验证；不需要重跑整个认证/配额矩阵。
3. 完整 Controller 初次异步绑定、单边创建失败恢复、扩容/保留数据，真实备份到新目录恢复、连续任务/重启/失租/失败重试，以及准入实际使用个人身份和卷，仍需完整流程验收。不要用“共享入口全绿”代替这些项目。

以上两项接口边界包含代码检查所见，不冒充已新增独立复现。由 W5 集中形成实际原生调用与状态/文件证据，后续只给具体责任方定点修，不重开所有 worker。

## 派工与现场边界

**现在只发原 W5：[R16L 完整验收提示词](../coordination/workers/R16L-W5-integrated-acceptance.md)。** W2 本轮结束，W1/W2/W3/W4 暂停新实现；不需要新 worker，也不需要等 W2 再给相同 ref。W5 交报告后由统筹决定是否能合流准备实盘，或按确切失败定位下一份小修。

本轮只复测指定 ref/自有临时文件/fake quota 与 NFS/回环随机 PG并归档报告；未 root、SSH、kubectl、下载、导入、改网关/真实库/个人文件/Home/工作区。只允许未来使用核验挂载在 /data 的计算 SSD，系统盘排除，物理硬配额/NFS/跨节点隔离留用户联合窗口。
