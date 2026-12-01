# 原W3 R31N：为批准公共PVC投影namespace配额

沿用原会话、工作树及分支，不新worker/子agent/分支，不自动联系其它会话。先读中央`docs/coordination/R31N-PUBLIC-PVC-QUOTA.md`和`docs/reports/COORDINATOR-R31M-DEPLOY-PREFLIGHT.md`。R31J/K已合流通过，不返工准入/CLI/公共PV清单/启动耗时。只改Runtime的本条消费/映射/投影及必要测试，本地提交不推main。

实际NAS清单server dry-run新增4份公共PVC全部被lab-runtime-budget拒绝：当前A/B namespace hard只有persistentvolumeclaims=1，requests.storage等Home容量。`project.quotaObject`只算Home/旧SSD；Policy将由原W2在每个desired-state user加同一批准字段`public_volume_claims: []string`。

贯通policy.User/真实Client验证→controller.desiredUser→desired.User→project.quotaObject，不能漏中间映射。仅对服务端批准的models/datasets，每份公共PVC增加1个计数及其固定1Gi请求的Kubernetes quota空间，和原Home/SSD相加。空/未批准保持旧值；未知/重复claim不获得额外权限。不得删除quota hard或统一给所有用户多2份PVC，不手改现场Quota，不把1Gi说成NAS硬限额/用户个人容量，不改变CPU/GPU/RAM/Pod额度、旧Home/SSD生命周期或停用语义。

公共PV/PVC仍由统筹按既有预绑定只读清单创建，别新增任意自动NFS创建。保已有Home/公共卷准入及网络规则，不改Policy/模板/前端/用户文件。

最小实跑覆盖：无批准旧1份、1份批准加1Gi、2份批准加2Gi（Home1Gi→quota3Gi、100Gi→102Gi）、未批准owner无增量、旧SSD相加及停用边界。必须消费W2实际HTTP JSON经Client/desiredUser后验证最终quota，不能只手填renderer。你可先单元实现，最终闭环等W2实际字段交付；不得写真实库/Secret/账号/集群/NAS、root/apply/导入/构建镜像或启停工作区。

不重跑旧全平台矩阵/全SHA/启动分析；报告`docs/reports/W3-R31N.md`，含ref和实际链路证据，交统筹统一包，W5随后仅短验新配额链。
