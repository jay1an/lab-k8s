# 原 W3：观察已调度的 Home init，避免重复 apply

沿原工作树、原分支、R22H `f9bcae3` 继续，只改 Runtime 的 Home init 同一链及小回归；不新 worker/分支，不 sudo/SSH/真实 API/库/Secret/NAS/用户文件，不下载/构建镜像。

R22H 已实际上线，Runtime Ready、无默认时钟崩溃。r22a 的受控 init 已在 lab-t4-02 真正 Succeeded、exitCode=0、UID/GID31011，文件写删/属主检查成功。但 `ensureHomeInit` 每轮先 Apply 再 Get；Kubernetes 调度后，现有 Pod 带 scheduler 写入的 `spec.nodeName`，即使新的 apply body 不含此字段，UPDATE 合并结果仍有。真实 admission 因“Home init may not use host namespaces or a fixed node”拒绝，控制器无法观察成功并回报，两个 Home 仍 PROVISIONING。

统筹用 Runtime SA 对同一实际 Pod 做了**纯 server dry-run**，body 删除 nodeName 仍复现完全相同 403，没有手工改 Pod/报 READY。有限证据：中央 `target/prepare-home-r22f/evidence/r22j-reapply-server-dry-run.json` 与 `r22h-init-2595eb2e-e0d1-49ab-afc7-dfde5c7ecedd.json`；不读 private。

请局部调整：先 Get 本次 PVC/task/attempt 确定的 init Pod。缺失才创建/apply；存在则核验与当前任务一致后直接观察 Running/Succeeded/Failed，不再次 apply 已调度的对象。保持 PVC UID、owner、claim、task/attempt、固定镜像、可信 UID/GID 绑定，不凭旧 attempt 的 Succeeded 完成新任务；正常 init/report/租约流程不改。**不要放宽 admission 的固定节点/跨用户安全规则，不准手工标 READY 或删除重建个人盘。**

统筹已给先失败回归：中央 `/home/jay1an/coder/development/services/lab-runtime/internal/controller/coordinator_r22j_scheduled_init_test.go`。复制到你的测试目录；已有同任务 Pod 的 Running/Succeeded 两种状态都带 scheduler nodeName，任何 PATCH 都返回真实403；应只读观察，Running 不报完成，Succeeded 经正常 init 接口完成。补/调整必要 fixture，使缺失时实际创建、错 PVC/task/owner 不被采用也受覆盖；不要为绕过测试删除 GET 校验或放宽准入。

运行 controller/admission 两包定向测试，交最小修复 ref 和 `docs/reports/W3-R22J.md`。无需全矩阵或新 W5 轮次；统筹直接复测并准备单 Runtime 更新，续接现有授权。W1/W2/W4/W5 无新任务。
