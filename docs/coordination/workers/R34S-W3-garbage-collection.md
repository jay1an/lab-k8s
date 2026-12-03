# R34S 准入规则阻塞 Kubernetes 垃圾回收

发给原 W3 `/home/jay1an/coder/worktrees/w3-round6-joint`。请基于中央当前集成源码修改你负责的 Runtime 准入逻辑。本轮 W1、W2 退役工具已经通过 W5 隔离验收。现场部署和旧对象处理由统筹执行。

统筹已经从官方 Coder 停用 `r8-member` 并发出停止作业 `f8f1b110-7eaa-475a-bfcd-5b1a4fc15cb4`。Terraform 持续等待删除旧 Deployment。其 Deployment `coder-3aaf7f16-e95f-4e45-a454-40a120aa249f` 和属下 ReplicaSet 均在旧成员专属命名空间，已有 `deletionTimestamp` 和 `foregroundDeletion`。控制面日志确认 `workspaces.lab-runtime.lab.example` 拒绝 `system:serviceaccount:kube-system:generic-garbage-collector` 的垃圾回收更新。旧预留仍为 COMMITTED。

只修正常前台删除所需的更新。识别精确的 Kubernetes 垃圾回收器身份，并对 `oldObject` 和 `object` 逐项比较，只有同一已进入删除流程的工作负载上移除 `foregroundDeletion` 的操作通过。保留对象身份、规格、所有者引用、标签、注解和受保护数据。若真实删除协议需要其他合法元数据过渡，请先给具体证据，再单独限制其允许范围。普通 CREATE、未删除对象、更改规格或归属、追加或移除其他 finalizer、伪造或缺失原对象继续由原规则处理。保持所有 webhook 校验和失败策略。

跑该准入入口的聚焦用例。正例覆盖实际 `apps/v1` ReplicaSet 和 Deployment 的上述更新。反例覆盖另一身份、CREATE、未删除对象、规格或标签变化以及 finalizer 变化异常。报告产品提交、测试命令、结果和现场部署依赖，更新 `docs/reports/W3-R34S.md`。本轮只用隔离测试，不操作现场对象或服务。
