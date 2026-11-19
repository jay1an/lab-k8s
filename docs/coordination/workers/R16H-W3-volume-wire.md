# 原W3：真正消费SSD，完成额度与卷绑定

以0185130为基线，守卫依赖/模板23项/身份准入已接受，不重做。直接读：

- `/home/jay1an/coder/development/docs/coordination/SSD-TASK-WIRE-R16H.md`
- `/home/jay1an/coder/development/docs/reports/COORDINATOR-R16G-REVIEW.md`

统筹已定字段/两阶段Ready和职责，你可立即写消费者，**不必等W2再次设计字段，也不以SSDProjection能decode当完成**。

1. 中央`/home/jay1an/coder/development/scripts/review/fixtures/r16g-runtime-ssd-quota_test.go.txt`：Home100GiB＋SSD10GiB经过真实desiredUser→UserObjects仍只渲染PVC1、storage100GiB。修实际Controller映射/desired/render，保留Home目标，资源额度包含两卷与合计；同人两个workspace不再加盘/翻倍承诺。无SSD旧CPU保持。
2. 本轮新SSD PV/PVC由Runtime控制器创建/核验和观测，W1只做compute后端，不给compute额外K8s写凭据。按协议backend_ready后创建Retain RWX NFS CSI卷；namespace/claim/pv/owner/UID/容量/来源受控，不接管外来对象/任意hostPath，不固定Pod到存盘节点。不等待整个空间READY才创建PVC。
3. Bound/容量/PV/claim/实例UID从实际Kube API读取，通过runtime角色binding-status回报W2；W2同时确认backend与binding才READY。补候选最小RBAC与限定两个owner作用范围、失败/重试/重启保数据。只本机fake Kube，不apply。
4. W2同协议可运行小ref后，消费真实DesiredState/Decide/admit/helper；本方负责UserProjection→Controller资源/绑定，不把这块都归为等W2。W2负责constraints.ssd等生产者，实际HTTP小链而非fixture helper；模板/work仍用受管claim，未Ready拒绝。
5. 测实际额度投影、PV/PVC create-or-verify、错owner/实例/容量拒绝、重放不重复创建、同人共享、stop/delete保留、无SSD兼容；保持已有身份正负例。网络候选仅节点/CSI能到受管NFS、普通Pod直RPC拒绝，真实CNI/NAT/跨节点/EDQUOT另联合，不因准入或YAML存在宣布网络通过。

交`docs/reports/W3-R16H.md`，先额度/资源消费者小ref，再对接W2完整字段，继续原branch。无root/SSH/kubectl/真实数据/部署/新worker或自动消息，不操作用户验收workspace。
