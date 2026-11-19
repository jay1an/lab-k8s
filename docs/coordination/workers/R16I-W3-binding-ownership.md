# 原W3：写前核验归属，绑定不能只看Bound

继续f3179a5；Home+SSD额度、原RealMount无关部分/模板/身份正例保留，不重做。直接读：
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R16H-REVIEW.md`
`/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`（2026-11-20绑定证据补充）。

中央`/home/jay1an/coder/development/scripts/review/fixtures/r16h-binding-proof_test.go.txt`：合法正例过，但容量不足、foreign NFS share、claimRef旧UID均报ready=true，且Reconcile会force-apply外来owner的PV。只fake API，真实集群未改。

1. **get-before-write**：SSD PV/PVC已有对象先核验owner/space/namespace、来源与绑定，再create-or-verify。外来owner、错来源、无法核验的实例在任何Apply/force之前拒绝；不修改/删除/接管，不用“写完再读标签”校验。保留Retain与原文件。
2. 绑定核验实际PV/PVC UID与claimRef(name/namespace/UID)、PV/PVC实际容量、NFS CSI driver/server/share、Retain/RWX、PVC volumeName与Bound。容量不足/resize未落实不能报成功；owner标签/Bound两项不足以证明期望磁盘。合法对象/重放保持。
3. 按统筹补充向W2发送结构化实际binding evidence，包含实例/容量/来源而非只有ready布尔；W2可运行小ref后对齐接收和两阶段状态。W2登记的本人目录要和实际卷源一致，不接其backend公共根当个人目录。
4. 加实际Controller＋fake Kube负例（含零写副作用）、扩容观测/错实例/重试/重启，旧合法额度与单owner共享正例保持。W2完整Decide.ssd小ref一到，用实际JSON经HTTPProvider→身份/卷准入检验，不只User.SSD能decode。

可独立先做写前与绑定校验，不等待重新设计字段；随后消费W2小ref，给`docs/reports/W3-R16I.md`。只本机合成，无root/SSH/kubectl/真实PV/用户文件/部署/新worker/自动消息，不扩大真实集群RBAC或发布范围。
