# W3：主模板真正受控，并完成确认释放

从 `/home/jay1an/coder/development` 的 `coordination-round4-v1` 建独立 `worker/w3-round4`。原 Runtime 测试与 v1.1 客户端方向保留，不拆代理。先读 `AGENTS.md`、统筹 R3 报告、`contracts/R4-EVIDENCE.md`、`contracts/runtime-evidence.v1.1.schema.json` 和 root 约定。

范围仍为 `services/lab-runtime/`、`deploy/lab-runtime/`、主工作区模板及相关文件；报告 `docs/reports/W3-R4.md`。W2 修改 helper 与生产者；W1 负责 Home 队列/执行。不要改他们文件来凑测试通过。

## 必须完成

1. **主模板接 gate**：当前 main.tf 完全没有 helper/dependency，只有 testdata 的占位工作负载，不算受控。所有受管实际工作负载先依赖真实 gate；消费 helper 的可信 namespace/home claim/UID/GID/build/reservation/revision，不再靠手工更新个人用户 map 才能开新账号。保留受控 synthetic import plan，真实 build 不得靠空 login_type 绕过。helper 私密参数只读 provisioner 环境。
2. Pod 添加并保护 R4-EVIDENCE 的 build/reservation/revision 标签；准入请求携带相同字段，防冒用旧 Workspace。资源解析与约束仍是最终拒绝；标准/高性能 GPU 不混算，0 是真实上限。
3. Observation 在成功完整 LIST 后保留真实 name/UID/build/reservation/revision/scan；missing 不能把 name/UID 清空。来自其他实例/旧对象的证据不能被 W2 用来释放当前实例。
4. 关闭 `TestCoordinatorR3UnconfirmedReleaseKeepsUID`：released=false 现在也删持久 UID，后续不能重试。按指定身份发送释放，只有确认该实例已释放才清状态；错误/false 不清，重启后继续，不能把旧 UID 复用到新 build。
5. 覆盖 Pending→停止（从未 Running）、Running→停止、Pod 替换/旧 miss 延迟到达、新 build、LIST 故障、控制器重启。W2 对未知状态保守占用；你不能为了展示空闲就定时退账。
6. 单写者和 ConfigMap 状态在失去 Lease 时正确停写；revision变化和新用户/Home状态不可被旧快照吞掉。统筹已给 RBAC 补限定 `resourceNames=[lab-runtime-provisioner]` 的 bind 权限，保留该限制，不给泛化 bind/escalate。
7. 保留 CPU-only 复用 T4 Worker，不新增 GPU NoSchedule taint；Scratch 禁用，控制节点不跑工作区。配置统一官方 Coder 候选，部署所需地址与身份由 W2 配置传入。

## 最终真实验收

原 integration-r3 脚本修正 URL 解析/CSRF 后基础 6 项 HTTP 集成通过，但它只验证无 Home/未知工作区，不足以称生命周期闭环。最终必须用统筹合成的 W1+W2 修订提交，真实 Lab API/PG + 真实 controller/client + 明确 fake Kube，跑：新用户 Namespace→Home Ready→官方 build 核实→helper allow→实际模板 gate→对象 Pending/Running→账本占用→停止/确认释放→重启恢复。写清精确 ref、失败退出码和证据。

固定 provider fmt/validate 之外，还要证明 gate 在 start 时会执行、拒绝会挡住实际 workload、stop/delete 在 Lab API 不可达时可完成规划释放。统筹已修正 helper 示例的 contains 参数类型（旧 start 结果竟是 false），不要只重复 validate 就宣称语义正确。

允许先提交客户端/模板，再在统筹提供 W1/W2 集成 ref 后补最终往返；不能退回旧协议或只交拒绝路径。root、集群写、server dry-run、真实节点标签和迁移继续待联合验收。
