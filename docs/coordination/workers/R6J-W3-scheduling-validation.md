# W3：补控制节点调度与输入语义校验

基线`coordination-round6-joint-review-v1`，先读ROUND6-JOINT、COORDINATOR-R6F。
原干净工作树新分支`worker/w3-round6-joint`，原目录归属不变，不新增worker。
wildcard/app标签/helper/精确回滚修改已通过，保持，不重做功能。

1. 统筹实际只读GET已确认：lab-control-01有`node-role.kubernetes.io/control-plane:NoSchedule`，
   计算节点无taint。W1 local PV只能在控制节点用，Coder没有toleration。给候选自身准确的
   control-plane/NoSchedule容忍，必要时明确management调度；**不改节点taint**。
   对真实W1 PV nodeAffinity和自己Pod调度约束做静态组合检查，不apply来验证。
2. 共同PVC固定`lab-coder-official/lab-platform-runtime`，保留默认，W1修PV claimRef/名称。
   共同ref读回双方渲染结果，证明相同namespace/claim、mountPath、UID/只读、helper与3provider路径。
3. 严格解析IP/CIDR和内部URL。当前renderer接受`999.0.0.179/32`和端口81000（`:8100*`误匹配）。
   拒绝非法IP、超界prefix/port、userinfo/query/path/fragment、重复冲突key；合法8100精确通过。
   继续数据解析，不恢复shell source；digest仍需固定来源而不是仅字符串看起来64位。
4. 交候选完整依赖/blocked状态，六对象渲染不等于平台ready。Policy投影3000由W2补齐真正patch，
   你读取其最终合成清单再确认网络选择、port、helper内部地址与Secret键，不只看policy.env。
5. 保留官方回环进程验证；合法启动等待PG时的超时不是错误，统筹新探针已调整。
   真实候选/原生连接/TLS/Caddy仍待现场，不执行root/集群写/server dry-run。

用新探针`r6f-candidate-probes.py --section pack-coder`参考定位，不能直接改探针来凑通过。
部署目录修复由你完成，跨owner输入变化提交准确建议而非修改别人的文件。
报告`docs/reports/W3-R6J.md`写commit、渲染/负例/组合约束结果、待现场项；4190和旧平台保留。
