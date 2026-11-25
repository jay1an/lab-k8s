# 原W3：补准入owner并集，修正执行先后

现在开始，可与原W2内存输入小修并行。沿原工作树/分支9376796/4688569继续，仅改home-pilot-r22操作材料和自己的报告；不新worker/分支，不sudo/SSH/真实API/Secret/NAS/集群写，不改Runtime Go规则或重打镜像。

中央只读确认现场：lab-runtime-workspace的**3个webhook** namespaceSelector，以及lab-runtime-static-pod/lab-runtime-static-workload两份**ValidatingAdmissionPolicy** spec.matchConstraints.namespaceSelector，全都显式owner-id In旧两UUID。VAPBinding本身无selector。旧owner为913005cc-de2e-4ecc-a987-8dd770bcaf98与ef9e04e7-5ecd-4248-8d0f-00eaf4a11286。

你README Stage1只追加Runtime --pilot-owners，并要求namespace selector untouched/不加新owner，导致新A/B不被3 webhook与2静态规则保护；W5原材料验收漏了此处。不是要扩大到全群：正确操作是所有上述selector保留managed-by标签/已有约束和旧owner，**精确追加A/B两新UUID**，Runtime owner列表也同样取并集。

1. 交实际可渲染的最小patch/操作器：从真实既有对象快照取selector，保留其它字段/规则/CA/failurePolicy，只生成两新owner的并集。缺/重复/无效UUID、缺原owner、缺任一3webhook/2VAP作用域时拒绝；不能去掉In条件、换全群selector、只改VAPBinding或只有文字说明。默认只读，实际apply留统筹。
2. 只做定向离线匹配：旧两owner和A/B均匹配；其它owner、无owner、基础设施NS不匹配；三个webhook/两VAP结果全覆盖。实际现场先更新准入保护与Runtime范围，再创建新用户workspace。
3. 修步骤循环：先按W2流程创建两OIDC身份/正常登录取得真实UUID，再追加保护/Runtime范围，随后等待NamespaceReady并申请Home。不能一面预检要真实UUID，一面把创建身份放到后面，也不能手造NamespaceReady。
4. 与W2小ref对齐A总4Gi/B2Gi；每workspace1000m/2Gi，A2ws/B1ws。更新本处模板/preflight/README，预算不足明确拒绝。不要重做已过Home初始化/备份引擎。

给小ref、必要定向结果与 `docs/reports/W3-R22F.md`；完成后原W5仅追加两点验收。W1 NAS独立试验准备接受且不依赖这项，不让全队等待或重做旧矩阵/SHA。
