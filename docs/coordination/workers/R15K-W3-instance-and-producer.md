# 原W3：收口两个控制器边界与真实Pod默认容忍项

原分支/工作树继续，合中央届时冻结的 `coordination-round15j-chain-review-v1`。W2 R15J已合流并通过中央官方协议回归，客户端线已经接通，不再等W2。模板affinity保持已过，不重写旧任务。

中央新 `services/lab-runtime/internal/controller/coordinator_r15k_integration_test.go` 实际启动Policy二进制/HTTP、随机PG，调用真实Runtime控制器；Coder/Kube为明确合成协议，不碰集群。五场景三过两失败：已删实例退账、LIST失败保护、上游503后重试均过；下面两处必须修。其后统筹已在当前控制服务上更新模板，真实Deployment/ReplicaSet创建成功，又定位到第3项，需一次收口。

1. **当前真实模板的Deployment没有被计入“存在对象”**。模板顶层metadata.labels是`app/workspace`，可信`lab.example/workspace-id`在spec.template.metadata.labels；当前扫描只看顶层该lab标签，将这份真实producer形状漏掉，联合测试仍有Deployment却退账。按受管Namespace/owner与可信模板字段识别工作负载，必要时交叉核对顶层兼容workspace标签/模板标签；不把无法判定归属当完整空证据。覆盖Deployment、其他受支持控制器/Job的真实metadata/template形状。不能为了让测试过而只把fixture改成你想要的顶层标签。
2. **成功退账后实例换代会永远跳过**。`prev.NeverCreatedReleased`的continue发生在build/reservation/spec_revision变化判断之前；旧实例已释放时，即便新实例身份不同也不会清标志。先验证实例身份和重置，再使用同实例“已完成”标记；新代次重新两次完整扫描和独立确认。测试是第一次已经真实退账后，再为同workspace生成新build/reservation/revision，不是第一次尚未完成时改ID。

3. **API server自动补入的两个原生容忍项被当成通配**。真实Pod CREATE被拒，events为`SECURITY_RULE: tolerations[0/1]: wildcard tolerations are forbidden`。该集群DefaultTolerationSeconds会在Pod上添加`node.kubernetes.io/not-ready`和`node.kubernetes.io/unreachable`，均`operator=Exists/effect=NoExecute/tolerationSeconds=300`；Deployment/ReplicaSet模板并未写这些。原Go规则一概禁止Exists，合法默认Pod因此永远无法创建。中央 `internal/admission/coordinator_r15k_native_test.go` 已复现正例失败、五个越界负例通过。只允许上述明确命名、NoExecute、空value、有限且不大于300秒的例外，仍拒通配/控制面/其它effect/无限或过长时间；cheap/final检查保持一致，不关准入/改集群默认插件/给普通Pod控制节点toleration。不要通过模板造其它容忍项绕过平台默认。

按目标测试修复，不放宽活Pod/未知LIST/终止状态等保护；可考虑将查询范围收紧到原试点Namespace，并确保所有声明完整的列表真正成功。不要改Policy业务或清现场账本。交 `W3-R15K.md` 和小提交；统筹一次重建/导入修正版Runtime，不分开让用户多次sudo。真实模板活动版本已为f9f1d78d-eea4-403c-bd98-9dee5cd34205，不重做导入修复。

复现所需固定本机入口已在统筹 `target/review-r15k/`：`lab-policy`、只允许r15_review_*回环随机库的`dbsql`及Go源，联合日志`joint-chain.log`。测试运行需要 `LAB_R15K_POLICY_BIN`、`LAB_R15K_SQL_TOOL`、`LAB_POLICY_TEST_DSN`；自己创建并最终DROP随机库，不能使用真实配置或读取private。其它字段从中央目标测试读取。worker不root/现场写/导入；本次无新增worker。
