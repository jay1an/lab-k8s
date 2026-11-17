# 原W3：先修真实wire丢容量，再完成A执行包

沿用原树/分支，合入 `coordination-round14-review-v1`，读 `docs/reports/COORDINATOR-R14.md`。publisher许可/500/ACL/CA五项已经通过，W4也过；不要再重做它们，不新worker。

1. **P0实际Home阻塞**：中央 `internal/controller/coordinator_r14_test.go` 用真实HTTP client接收W2 JSON `quota.home_storage_bytes=64MiB`，最后Kube请求却PVC=0/storage=0。补消费者 `policy.QuotaProjection` 及 `desiredUser` 完整映射/校验，保留中央wire回归，不用只给renderer直接赋值的新测试替代；验证初建Home未ready也允许预算内PVC、调整前后容量变化、缺预算明确0。
2. 完整输入正例现在render-runtime exit0但完全忽略runtimeImage，输出默认registry...:0.1.0。修到最终实际Deployment用传入镜像；owner名单/内部Policy URL/TLS来源也要真正进入对象/执行步骤，非法输入拒绝。例子不能只测缺参blocked。
3. A当前只有11个Runtime对象，缺TLS Secret/私有Policy-token接线及W1维护SA/Bindings组成。交能由统筹传入真实私有文件后完成的具体本地准备/联合执行入口（默认plan、明确execute），不要再只echo步骤。TLS私钥不入Git/日志；可渲染到0700私有包或在root步骤由文件建Secret，必须明确依赖与顺序。
4. B现在只有admission的5对象，没有CA ConfigMap/实际发布和Policy template/version登记入口。补真实命令/脚本与读回；真实secret/digest由统筹提供但不能省实现。A/B同一服务TLS；免费组织可见说明保留，两owner严格控制controller/准入和实际Pod。

优先单独提交可运行A包，让统筹可先推进Runtime+Home，B接着补，不用等待网页返工或重新盘点镜像。与W1对接最小维护RBAC，W2只补legacy迁移，别覆盖其DTO。现有runtime-pack/两计算节点工作区镜像复用，只重建确实变更的服务。

用完整合成输入验证**最终对象**与输入一致、必需引用/执行链可用；中央渲染证据 `target/review-r14/render/results.json` 仅合成，不可部署。跑目标wire/owner范围/任务可领取接线，不重做整包SHA/旧完整认证矩阵。真实root/集群/库/账号/模板/工作区仍由联合窗口执行，worker不现场写/读live私密。交 `docs/reports/W3-R14F.md`。
