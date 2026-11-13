# W3 第三轮：只对接真实 v1.1，并验证资源闭环

你负责执行、准入和模板。统筹已复跑你 R2 自身的 Go/vet，通过；但 R2 接的是旧 W2 v1.0，不是 W2 已完成的 R2。本轮不再重复旧 Namespace/HMAC 冲突实验，直接按冻结契约接线，不拆代理。

## 基线与范围

从 `/home/jay1an/coder/development` 的 `coordination-round3-v1` 建独立 `worker/w3-round3`。该 ref **确实包含 W2 最新 R2 和 W1 最新 R2**，不再去旧 `w2-policy-backend` 目录读源码。保留已有工作，不 reset/clean。

必读 `AGENTS.md`、`contracts/FREEZE-v1.1.md`、`docs/reports/COORDINATOR-R2.md`、`contracts/lab-platform.v1.1-semantics.md` 和 root 约定。保持原 W3 范围，报告 `docs/reports/W3-R3.md`。

## 只采用以下新协议

内部独立监听，**Bearer runtime 角色**；GET 批量 `/internal/v1/runtime/desired-state`，POST `/runtime/namespaces`、`/runtime/observations`、只读 `/admission/decide` 与证据充分的 `/workspaces/{id}/released`。删除生产路径上的旧 HMAC、单用户 snapshot/binding、user-file 目录与已过时 Secret 变量。

优先复用已有 `decision.HTTPProvider` 接新只读 decide，不在 W3 再计算一份 tier/Grant 规则。业务权限与账本属于 W2，静态安全、真实资源规格提取与最终拒绝属于你。

## 必须完成

1. 新 shared schema 要求 Home/Workspace 字段、ready、revision、build/reservation 与样例一致；namespace status 真正回报 W2。还未 Ready 的新用户先有安全 Namespace，不相互等待。
2. Allow 但缺失绑定约束、负数/不完整规格或错误 owner/池必须拒绝；0 GPU/0 Scratch 是真实上限，不按“没限制”解释。Deployment/ReplicaSet/Pod 多次检查同一已授权实例，不重复扣额度。
3. 主模板 Pod 加上 observer 使用的受控 managed-by 标签，或改为从受管 Namespace/可信对象枚举；目前 observer 标签选择器选不到模板创建的 Pod。owner 由可信 Namespace 取，不单信 Pod 标签。
4. 观察含真实 Pending/Running/Terminating/失败/不存在与 UID/build，接 W2 兑现和释放。不能只靠进程内 seen 集合；重启可恢复。LIST/网络错误不算消失，旧报告不释放新实例。与 W2 共同跑“创建→观察→占用→停止→确认释放”的流程。
5. 并发投影需 leader/单写者或真正可证明的 revision 原子约束；现有“先 GET revision 再 SSA”不能防并发旧快照回写。限定 RoleBinding bind 权限到单个受管 ClusterRole，不使用 cluster-admin/泛化 escalate。
6. CPU-only 继续复用 T4 Worker。首期不新增会阻断 CPU 的 GPU NoSchedule taint；如果未来启用必须连同合法容忍、静态规则和验收一起设计。保留 GPU 池/型号与后台授权校验。
7. 接入 W2 可信模板 helper 的真实 gate，原生 UI/API/CLI/Start/Update 都受控；Stop/Delete 正常。保持 `/home/<用户名>`、官方 Agent/IDE、现有网络能力，Scratch 继续显式关闭。
8. manifest、配置和网络统一候选 Coder 的 Namespace/SA/Service/端口，不能在 lab-coder-official 候选上还访问旧 lab-coder-pilot。
9. 修复 `integration-r2.sh`：使用**同一集成 ref 的新 W2**及对应双监听/角色配置；不得把预期不兼容当联调成功。不要 `go test | tail` 掩盖退出码；测试失败脚本必须非零。只创建自己的随机测试库/Schema，不能随环境变量 DROP 已存在库。

对接目标已固定；W2 本轮正在修 producer，若最终流程暂未通过，先交 client/静态检查与精确失败证据，统筹给修订 ref 后再跑，不自行回退旧 API。

最终交付分支、commit、`W3-R3.md`、真实 W2 HTTP/PostgreSQL（Kube 可明确 fake）证据、退出码与未执行项。root、集群部署、server dry-run、节点标签/taint 和迁移仍留到用户与统筹验收。
