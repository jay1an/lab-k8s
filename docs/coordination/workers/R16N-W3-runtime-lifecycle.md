# 原 W3：修 SSD 初建恢复与增长路径

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 的原分支，从 `8e8cc05` 继续，不新建worker/工作树/分支。中央根 `/home/jay1an/coder/development`，先读 `docs/reports/COORDINATOR-R16M-REVIEW.md` 和 `docs/coordination/workers/ROUND16N-RUNTIME-CLOSURE.md`。

W1 `2817c38`、W2 `f8e0a49` 已可用，原四项接口接线及后来三个缺陷都关闭，不返工。现在只修这两个已由实际Controller复现的生命周期问题：

1. `verifyExistingSSD` 当前只要PV/PVC缺一个就永远拒绝。真实初建PV已成功写、PVC一次503，下一轮应在确认已存在一侧属于同owner/space/source/容量/受控卷后，安全补齐缺失一侧，不要求用户删除PV。**仅初建可恢复状态放行**；外来卷/错source/旧claimRef实例/已被其它对象绑定的Retain卷仍必须写前拒绝。不要照W5旧fixture带旧claimRef UID就一律补建，也不能用删除个人PV/PVC或清数据实现恢复。保持现有UID/owner校验与Retain。
2. 同owner/source/实例的已Bound 32MiB基线可用；目标增长48MiB后，前置检查因实际容量还32MiB而在任何更新前拒绝，无法增长。区分目标与观测：能进入受控、Kubernetes允许的扩容流程，实际容量未确认前不假Ready；保持个人路径/卷实例/数据不变，不把扩容做成重建用户盘或偷偷缩容。检查当前静态NFS CSI/PVC更新方式是否被实际API允许，若需要最小部署配置配套，一并准备离线产物并明确限制，不能以fake PATCH200冒充实盘扩容成功。

先交最小产品提交供W5消费；运行中央确定性目标并修到绿：

```bash
python3 /home/jay1an/coder/development/scripts/review/run-ssd-runtime-lifecycle.py --runtime-ref <W3新提交>
```

当前基线两失败在 `target/review-ssd-runtime/run-17fbd8fd/`。此入口不需PG/集群，归档完整相关deploy依赖、使用缓存Go，实际Controller配明确fake Kube/Policy。初建目标真的先写PV再注入PVC503，无旧claimRef；增长目标先验证合法Bound基线再提高容量，不删除断言或只改成接受错误。已有外来对象/UID/绑定/额度负例按受影响范围回归，不能靠放宽所有检查变绿。

交 `docs/reports/W3-R16N.md`：小提交、实际命令/结果、合法恢复和错误旧实例的区别、扩容实际支持方式/观测等待、未执行现场项。W5会用新ref接回完整Controller/Policy链，不要停在“后续联调”或另造协议。只改自己Runtime/必要最小部署配置，不改W1/W2/W4产品。

无root/SSH/kubectl（含只读现场）、真实库/Secret/实际/data/用户workspace/下载/导入/网关/部署/新worker/自动消息。缓存工具可用，无须下载；/data计算SSD限定、系统盘排除、Home和既有用户工作区保留。真实CSI/NFS/内核/网络扩容仍后续用户联合验收。
