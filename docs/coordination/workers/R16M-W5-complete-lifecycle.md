# 原 W5：补完未执行项，随后验两方小修

本轮报告已收到，三项旧缺陷已关闭；剩余范围请按 [R16N W5提示词](R16N-W5-final-consumers.md)继续，不再等待W1旧提交。实际Runtime两项由原W3定点修，W5其它独立目标现在即可执行。

继续原W5工作位置，不再新建worktree/分支/worker；使用指定ref归档到本次自己的target目录即可。中央 `/home/jay1an/coder/development`：读 `docs/reports/COORDINATOR-R16L-REVIEW.md`、`docs/coordination/workers/ROUND16M-PARALLEL-CLOSURE.md` 和原 `R16L-W5-integrated-acceptance.md`。你的R16L报告已读，三个问题由统筹确定性复现，基础链/实际恢复进展接受，不重跑旧8项或再用旧代码重复报三项作为全部交付。

**与W1/W2同时开始。** 先完成下面不依赖两修复的遗漏，最后三项回归等它们明确的小ref。

1. 完成原先明确要求而未执行的 **实际 Controller 两用户生命周期**：32/48MiB两个统一身份，各自原生backend完成后由真正Controller读取fake Kube，走初次无卷→创建→Pending→Bound；至少PV/PVC单边创建失败→下一轮重试；实际扩容后容量观察、Retain及文件保留。不只再跑旧Controller单元测试或Runtime Client手填evidence。归档时带它实际读取的 `deploy/` 依赖或从正确完整固定源码读取；已有路径问题应在自己的QA准备中解决，不停在“目录缺失”。W3仍 `8e8cc05`，发现具体问题给方法/输入/写入前后，不代改产品。
2. 原任务的剩余独立项继续：自动与手动单活动任务、关闭后不再调度、实际长任务续租/失租/重启结果、错误代次拒绝/幂等，停止/删除一个workspace不删个人空间；实际Decide/admit/helper→模板/PodSpec使用个人claim/UID/READY。不要用grep命中字段、公开申请201、模块测试全过替代目标调用。若某项被具体产品缺陷阻断，明确该调用并继续其它独立项。
3. 备份恢复已验证普通文件/用户manifest/空目录的实际方法，不必从头重做；用新W1 ref验证同秒连续/失败立即重试且旧新代次分别可恢复，保旧不覆盖。真实NAS/内核/NFS仍后续现场，不把fake恢复当实盘通过。
4. 原完成时间fixture把生产者时间设为created之前，应更正；统筹新增有效时间线和原生多节点范围目标可直接复用：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-native-smoke.py \
  --suite lifecycle --storage-ref <W1新ref> --policy-ref <W2新ref> --runtime-ref 8e8cc05
```

它只跑新的同秒备份/恢复、完成时间和原生范围，不重复旧基本8项；时间明确created12:00→completed12:01→received12:02，租约有效，不手改任务PENDING/READY或生产者业务body。多后端要求实际循环先过滤，不先租别节点再报失败；带范围API能力已过，不能代替循环。

交 `docs/reports/W5-R16M.md` 及可重复运行QA/入口，列各实际来源ref、输入/调用/状态与文件断言，通过/失败/被具体调用阻断/未执行分别记。没有必要跑全量旧SHA/身份/Home/GPU。最终报告必须覆盖原未执行项的实际结果，不再以“本轮做完”代替完整范围；失败如实报告，后续统筹只派责任方小修。

只自有合成临时数据/缓存工具/自有随机PG finally DROP，fake Kube/内核明确。无root/SSH/kubectl（含只读）、真实库/Secret/实际/data/用户工作区/下载/导入/网关/部署/自动消息/新worker。只/data计算SSD、系统盘排除/旧Home和workspace保留；统筹验收后再决定真实联合窗口。
