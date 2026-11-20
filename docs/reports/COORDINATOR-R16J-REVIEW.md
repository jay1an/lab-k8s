# R16J 原生接线验收

2026-11-20（新加坡）。已读 W1 `6821385`（实现 `5d609eb`）和 W2 `430f8a9`（实现 `9766d3b`/`975f42d`）报告，并以这两份提交及 W3 `8e8cc05` 的实际客户端独立复验。没有新开 worker；W3/W4 暂停，W5 尚未达到整链前置。

## 已通过的部分

- W1 实际 `SSDClient.report` 必带 owner，冲突身份无法覆盖，2 个直接调用目标通过。此项关闭，不重派 W1。
- W1 原生 Client/Runner/Executor → W2 真实 HTTP/随机 PG 开通回报通过，空间保持 PROVISIONING、backend_ready=true、binding_ready=false，配置 revision 不增加。
- W2 已能接收 W1 的 project/owner/quota 实际读回对象，旧字段不一致问题关闭。受保护身份登记入口及无登记拒绝已实现。

## 仍未通过的四项

| 实际调用 | 独立结果 | 责任位置 |
| --- | --- | --- |
| 两个已登记独立身份的用户分别 claim | 第二个 execution 仍 UID10000/project100000，登记应为 UID10001/project100001，storage_path 为空 | W2 `httpapi/ssd.go:handleClaimSSDTask` 仍从 backend 取身份；`SSDBackendForSpace` 只返回 backend，未合入 space/identity |
| W3 实际 `Client.ReportSSDBinding` → W2 真实接口 | 409；合法证据位于 `evidence` 内，接收器却解码平铺字段 | W2 `handleSSDBindingStatus`、`SSDBindingEvidence`；应消费现有 W3 包络，不改生产者凑接收器 |
| W1 实际临时文件备份 → Runner 的 sync 结果 → W2 类型 | 字符串 generation 无法解码为 int64 | W2 `model.SSDTaskReport.BackupGeneration` 和 migration0017；实际代次是 `gen-…` 字符串，不能改成假的整数 |
| 公开 API 配置 33MiB+1B | 仍为 34603009，预期向上取整至 35651584 后再承诺/下发 | W2 `SetSSDDesired` 尚未做整 MiB 规范化 |

W2 报告写“execution 取个人身份”“desired 向上取整”，实际主路径仍未落实；以上是指定新提交的独立结果，不是旧快照。

另有两项源码核对：binding 的 share 仍与 backend 共用 nfs_path 比较，应该比较本人 space.storage_path；sync 的 SQL 只写 status/source_snapshot_at/服务端 now/错误，未保存 generation、mode、files、bytes，也未采用生产者 completed_at。新增模型字段和数据库列并不等于结果已保存。报告中相应“已持久化”结论暂不接受。claim 按 backend/node 分派，W2 报告明确仍未完成，保留为收尾项。

## 测试入口与边界

[共享入口](../../scripts/review/run-ssd-native-smoke.py)新增可选 `--runtime-ref`，编译并调用指定提交的真实 Runtime 客户端；不重写其 JSON 包络。固定三个提交的实际运行：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --storage-ref 6821385 --policy-ref 430f8a9 --runtime-ref 8e8cc05
```

最终复跑证据：`target/review-ssd-native/run-315c4548/`，client 2/2 通过；HTTP/类型/容量 6 个目标为 2 通过、4 失败；没有 skip、构建成功，自有随机库最终 DROP 成功。fixture 的原生同步时钟与 API 合成时钟对齐，不让两个测试时钟不一致制造额外失败。

绑定测试通过后会继续走公开 sync 申请 → 原生 Runner 发布文件 → 校验数据库结果及最近成功时间，防止只修改解码类型就宣布完成。当前在绑定 409 处停止，**这部分持久化断言尚未执行**。独立 sync 类型目标只隔离实际备份结果与接收类型，不声称已完成整条同步链。Runtime 测试输入为明确合成的有效观察，调用真实 Client；完整 Controller 读取 fake Kube、初次异步绑定、单边失败恢复和扩容仍由 W5 后续验收。

只使用指定 ref 归档、临时目录、fake quota/NFS 和既有回环合成 PG；未合产品、访问真实库/集群/Secret、下载、sudo、部署或改 Home/用户工作区。真实 /data 硬配额、NFS、跨节点访问和网络隔离仍待后续联合窗口。

## 下一步

**现在只把 [R16K W2 提示词](../coordination/workers/R16K-W2-native-integration.md) 发给原 W2。** W1 本次报文任务接受并暂停；W3/W4 暂停。W2 不再等 W1 新 ref，直接消费上述现成提交，修完主路径并实际跑共享入口。全绿后由统筹确认，再让原 W5 按 [完整流程任务](../coordination/workers/R16J-W5-full-flow.md) 验收，不让用户先 sudo 试尚未接通的代码。
