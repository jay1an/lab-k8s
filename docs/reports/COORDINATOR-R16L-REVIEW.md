# R16L W5 部分验收已核对，三项修复与剩余验收并行

2026-11-20（新加坡）。已读 W5 交到中央的 `docs/reports/W5-R16L.md`，查看其固定归档 `/home/jay1an/coder/target-r15l/w5/r16l/` 的 QA 源码。W1 `6821385`、W2 `76cc61e`、W3 `8e8cc05` 不变。本轮没有产品合流或现场操作。

## 当前结论

W5 完成了部分方法/接口验收并如实列出了未执行项；**完整流程任务尚未完成，不能进入真实 SSD/NFS 部署。** 上轮已通过的基本接线保持，不重开四个旧缺陷。

实际备份/恢复能保留用户 manifest.json、普通文件与空目录，这是有效进展。W5 的完整 Controller 两用户、初次异步绑定/单边失败恢复/扩容、调度与重启失租、实际模板/PodSpec 消费者均未执行；旧单元测试通过和 grep 存在字段不能代替这些场景。

## 三项缺陷的独立复现

新增 [增量测试入口](../../scripts/review/run-ssd-native-smoke.py) 的 `--suite lifecycle`，只跑这批生命周期目标，不重复旧八项：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite lifecycle --storage-ref 6821385 --policy-ref 76cc61e --runtime-ref 8e8cc05
```

最终证据 `target/review-ssd-native/run-574d8dfc/`：实际恢复正例通过（用户manifest.json、二进制和空目录），同秒备份、有效时间线的成功时间、原生跨节点 claim 三项均失败，无skip、编译成功，随机库最终 DROP 成功。没有重复旧八项基本链。

| 问题 | 实际证据 | 责任 |
| --- | --- | --- |
| 同秒连续备份或立即重试失败 | 固定同一合成秒，先发布、符号链接负例拒绝、移除后重试；新发布撞既有非空 `gen-<同秒>` 目录，SSDError/Errno39 | W1 生成/发布代次 |
| 最近成功时间错误 | 任务12:00创建，原生实际备份12:01完成，12:02通过原Client回报且租约有效；task.completed_at正确12:01，settings.last_success_at却12:02 | W2 成功时间更新 |
| 节点01租走节点02任务并标失败 | API 带受控backend/node过滤能留任务PENDING；随后原Client/Runner只发worker_id，任务被租走，attempt=1、FAILED/EXECUTION_MISMATCH | W1 客户端/循环范围接线；W2现有过滤可复用 |

没有用 SQL seed READY、重写生产者业务结果或复用真实库。Runtime 使用实际 Client，但输入卷观察为合成；实际内核/NFS为fake。

W5 原时间测试把 completed_at 设在任务创建之前（11:55 vs 12:00），不符合任务中的有效时间线要求。本次独立测试改为真实 handler 的可控时钟，证明 `created < completed < received < lease_until` 后仍复现同一缺陷；不能把原来无效时间线当严格证据。原跨节点用例曾把已租任务SQL改回PENDING，本次独立测试不重置任务，先负范围读取保持未租，再由原客户端触达，结论成立。

## 当前派工与依赖

**原 W1、W2、W5 三份可以现在同时发送，不需新 worker。** [本轮顺序](../coordination/workers/ROUND16M-PARALLEL-CLOSURE.md)。

- W1 只修同秒代次发布与原生 claim 范围，保留已通过报文/读回/恢复行为。
- W2 只修实际完成时间的成功记录，不重做已通过基本链，不增加另一套字段。
- W5 立即完成原任务未执行的 Controller/生命周期/消费者，不等两修复；最终三项回归等 W1/W2 明确新提交，再用其新 ref 跑，不用旧版本再次报同样问题。发现具体 Runtime 缺陷再定位，不凭未执行就派 W3 重写。

W3/W4 暂停新实现。完整验收后由统筹按具体失败派最小修复，或准备明确实盘窗口。/data挂载计算SSD限定、系统盘排除、现有Home/用户工作区/旧数据保留；无本轮 root/SSH/kubectl/真实库/Secret/下载/导入/网关/部署。
