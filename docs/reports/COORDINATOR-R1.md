# 第一轮统筹验收与第二轮安排

结论：三份报告已直接读取，代码已导入评审分支；现有单元/隔离数据库测试通过，但跨模块集成未通过。不能据此进入 root 或线上部署验收。用户随后提供新蓝图，第二轮改走官方 Coder 成品 + 独立 Lab API/Portal，见 `docs/coordination/ADR-002-OFFICIAL-CODER.md`。

## 收到的提交

| Worker | 原分支交付 HEAD | 评审结论 |
| --- | --- | --- |
| W1 | `af237ef`，含 `9a38edc` / `980c4be` | 存储/恢复工具可保留，需要修复真实对象幂等与跨模块接线 |
| W2 | `462f637`，含 5 个提交 | 独立业务服务可保留；源码 bridge 不可部署，需用官方 API/模板方案替换 |
| W3 | `5c19ef0` | 执行层可保留，需要统一协议、补齐对账与供给端 |

报告原文已并入 `docs/reports/W1.md`、`W2.md`、`W3.md`，保留原 worker 的实测与未执行说明。统筹未修改原 worker 分支。

## 统筹实际复验

- W1：执行器 19 项、存储 45 项 unittest 通过；执行器测试另出现一次 BrokenPipe 日志，未导致失败，应补正常断连处理。
- W2：在原 worker 的本机隔离 PostgreSQL（loopback 55432，`labpolicy_test`，测试自动创建独立 schema）复跑 `go test -count=1 ./...` 与 `go vet ./...` 通过；没有连接线上数据库。
- W3：`go test ./... -count=1`、`go vet ./...` 通过。
- W1 额外行为探针：已绑定 PV 的 claimRef 增加正常 UID/resourceVersion 后被误判冲突；PVC 实际容量 `1Gi` 对期望 `1024Mi` 被误判未 Bound，均已在纯内存 fixture 重现。
- W2 额外权限探针：以普通用户的 bridge envelope（`admin=false`、`service=coder-policy-bridge`）访问另一个合成用户的内部 snapshot，实际返回 200，预期应拒绝。临时测试退出 1，证明原测试遗漏该路径；临时测试文件已移除，未改原 worker 文件。
- 固定上游归档 SHA-256 已核对、在统筹忽略的 target 目录展开、旧 policy overlay 可应用。完整 Coder 编译进入缺失依赖下载阶段后已停止；不宣称编译通过。源码比对确认 overlay 引用不存在的 `WorkspaceTransitionUpdate` 和 `Workspace.TemplateVersionID`。新路线不继续构建该 overlay。
- 没有 sudo、系统安装、集群写入、磁盘或配额写入、数据库切换、网页发布。

## 阻断项

### B01：Namespace、归属标签和 API 不一致

W1 生成 `u-<uuid32>`，检查 `resources.lab.internal/user-id`；W2 使用 `lab-ws-<前 8 hex>`；W3 使用 `coder-u-<完整 UUID>` 和 `lab.example/owner-id`。三者无法直接联调。

W3 调用 `/internal/v1/admission/decide`、批量 desired-state 与状态回报，并用 Bearer；W2 提供另一前缀的 workspace-build 预留等接口，使用 HMAC，缺少该只读动态判定与批量状态接线。必须先统一，不可仅改 URL 解决。

### B02：旧 Web bridge 可将普通用户请求变成内部服务调用

旧 Handler 代理 `/api/v2/lab/platform` 下全部路径并签名，包含 `/internal/v1`；内部 guard 只检查 service 非空与共用签名，多个内部 handler 未检查当前用户所有权或服务角色。统筹纯本地测试复现普通用户 envelope 读取他人内部 snapshot。

第二轮停用旧 bridge，公共/内部路由和服务身份隔离；必须新增通过实际 HTTP 入口触发的回归测试，不能只验证 public `/admin` 权限。

### B03：Home 自动开通与状态链路尚未实现

W2 的 `RequestHomeProvision` 只把数据库设成 PROVISIONING，未调 W1，`UpdateHome` 没有对应完整任务/可信回报路径。W1 是仅 Unix Socket、默认 root peer；W2 是 Kubernetes 服务，缺少可部署的窄接口接线与 systemd/RBAC。

W3 的 desired 校验要求 active 用户已有 Home claim，可能阻断 Namespace 先创建。W1 不负责安装动态 NFS export，现有 `prepare()` 只准备目录/配额；新导出如何生效和验证必须明确。仅 PVC Bound 不代表已经能挂载。

### B04：W1 的真实 PV/PVC 幂等处理有误

`lab_storage/kube.py:verify_volume` 对 claimRef 整个字典精确相等；Kubernetes 绑定后正常追加字段会导致重试误报。`wait_claim_bound` 对容量字符串精确相等，等价 Quantity 会超时。`_binding()` 的可配置 prefix 与旧 renderer 的硬编码命名也会分叉。需用真实 API 形状的 fixture 修复，而非继续只测简化 fake。

### B05：多个工作区、更新和生命周期不完整

W2 migration 对 `workspace_bindings(namespace)` 建唯一索引，阻止同一用户 Namespace 中多个 Workspace。`RegisterBinding` 又将同 owner 的规格更新视为永久冲突。

旧 hook 在 build 记录创建后就 Complete/释放 Stop 占用，不能证明 Pod 已运行/消失；`Abandon` 没有完整失败挂钩。`ReportUsage` 只记观察与查少量漂移，服务主循环没有完整资源对账。取消源码 hook 后，应以受控模板/公开 API + 真实对象对账重新完成，不用只改变回调时机掩盖缺口。

### B06：执行层仍有供给和部署缺口

W1 的静态 Scratch PV/PVC 分配不是 W3 Generic Ephemeral Volume 的动态供应器。W3 未将真实 Pod 占用接到 W2；Quota 遇到 0 值省略字段，会削弱硬上限；两副本控制器没有明确 leader/单写者或 revision 防旧快照回写。创建 RoleBinding 所需的权限也需最小范围验证，不能靠扩大为 cluster-admin。

### B07：现场操作说明不可直接执行

W1 P1 Secret 中连接串仍有 `<same>` 占位；“Secret 中不含明文”的说法不准确，需说明 Secret 不等于加密。报告 P2 使用 `kubectl delete -f` 整份含 PV/PVC 的清单，与保留这些对象相冲突。

P3 直接缩容旧 Coder 会删除包含注入式运行文件的 Pod；必须先备齐可重建官方候选环境、恢复与回滚包。新蓝图要求独立候选验证，不能照旧命令顺序切现网。W1 关于两块数据 SSD“均未启用”的摘要也超出证据：当前仅 lab-t4-01 确认未启用，lab-t4-02 尚未核实。

## 下一轮验收门槛

1. W2/W3 先证明不修改 Coder 源码也能建立可信身份/规格/授权关联，覆盖原生 Create/Start/Update/CLI 与失败补偿。
2. 统一 Namespace、内部鉴权、schema 与状态机；W2 提交 v1.1 候选，统筹冻结后 W1/W3/W4 同时消费。
3. W1 修复 PV/PVC 回归、提交可运行的任务领取/结果回报和官方 Coder 候选配置；W3 完成真实 HTTP 协议与对账、零配额和引导顺序。
4. 在用户态做跨服务流程测试，使用真实 PostgreSQL与真实 HTTP/Socket、模拟 Kubernetes API；不冒充真实集群 e2e。
5. 再启动 W4 独立 Portal 的真实接口联调。root 与现场部署继续留给用户和统筹。
