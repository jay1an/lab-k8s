# R50 隔离 webhook 现场验收

2026-12-19，中央 c54b8a81。scripts/operations/exchange_admission_trial.py 在临时控制区 exad-cae89a8a80ed 用非特权缓存容器装入候选 Runtime 二进制，独立 TLS 服务，仅匹配一个随机合成命名空间内 PVC、Pod 和 Deployment 的 CREATE。两个独立身份通过 Kubernetes API Server 实际调用 webhook，使用 server dry-run，不落地业务对象。

六项均通过。错误代次 PVC 被拒绝，正常 PVC 通过。pending 时 DAV 被拒绝，合成 ready 注解生效后 DAV 通过。两个专用账号提交普通工作负载均被拒绝。临时 webhook、命名空间、ClusterRole 和绑定已清理。两个工作区与 Cloud 正常，四个 home 备份在 30 小时内。未接入正式 Policy 或验证真实镜像调度及动态 PV 全生命周期。

初始化采用与节点缓存摘要相同的 cpu.oci.tar，经 Buildah 离线构建。DAV 取前轮已验证 OCI。scripts/operations/exchange_stage.sh 固定两个摘要与 01 本机产物路径，无参打包和逐层校验通过。两台节点均拒绝 SSH 批处理认证，需在 01 终端执行 bash scripts/operations/exchange_stage.sh --stage。导入分支待现场验证，导入后按 Never 验证两台节点镜像，再推进完整隔离发布。正式交换区和日备仍关闭。
