# W3 R50 第九轮 · 真实运行中工作区的停写与阻止重建

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `ac88198c` |
| 源码提交 | `cf84307a` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R50-EXCHANGE-09.md` |

允许范围内只改 `services/lab-runtime/`、`deploy/lab-runtime/r50-exchange-pilot/` 及本报告。
没有修改中央脚本、其他工作树、真实集群、NAS、凭据、用户文件或发布配置。

## 实现

### 默认关闭的单账号撤权执行器

新增 `services/lab-runtime/internal/offboard`，由 controller 的既有 leader 租约回调在
每个 reconcile 末尾调用；未配置时保持 nil，默认关闭。启动配置为：

- `LAB_EXCHANGE_OFFBOARD_ENABLED=1`（默认 false）
- `LAB_EXCHANGE_OFFBOARD_OWNER`（单一 Coder owner UUID）
- `LAB_EXCHANGE_OFFBOARD_STORAGE_ID`（单一 storage_id）
- `LAB_EXCHANGE_OFFBOARD_CODER_URL`
- `LAB_EXCHANGE_OFFBOARD_CODER_TOKEN_FILE`（专用 Coder 写 token，不复用 builder/expiry 共享凭据）

校验和流程：

1. 从 Policy desired state 找到配置的单一 owner/storage，要求 `exchange.phase=revoked`
   和当前 generation；旧代次或重新授权（ready/pending/new generation）不触发停机并清空
   旧代次操作状态。
2. 确认 live namespace 的 `lab.example/exchange-phase/generation/storage-id/claim`
   注释已被 controller 写入 revoked 代次（这正是 admission 实际读取的准入事实）；未生效
   时只报告 waiting，不定位也不调用 Stop。
3. 只列出 owner namespace 中挂载该 claim 的 Pod：
   - 普通 workspace Pod 必须核对 owner UUID、workspace ID、build ID、namespace 和 claim；
   - 通过 Coder API 读取 workspace 当前 owner 和最新 build，要求 owner、workspace ID、
     Pod build 与最新 build 一致；
   - DAV Pod、bootstrap Pod 分别报告为遗留，不按 workspace 停机；
   - 其他 owner、缺少身份标签、无关普通 workspace、Home 卷 Pod 不停止；
   - 观察/API 失败时不执行不确定对象的 Stop，并保存/报告失败。
4. 对符合条件的 workspace 调用已有 `expiry.NewCoderClient` 的官方 stop transition
   (`POST /api/v2/workspaces/<id>/builds {"transition":"stop"}`)，回读 workspace
   最新 build 为 `stopped` 且旧 Pod 消失后才标记 stopped；`stopped` build ID 与网络
   停止 build ID（transition build）都可能出现，两者都接受，其他 build 变化标记阻塞。
5. 全账号禁用（Policy `user.status=suspended`）时才按配置的单 owner UUID 调用 Coder
   `PUT /api/v2/users/<id>/status/suspend`；单纯 exchange revoked 不调用。账户服务失败
   会记录有界重试状态，但不会自动重新授权或扩大到其他账号。
6. 状态持久化到 `lab-runtime-exchange-offboard` ConfigMap：每个 workspace/build 的
   stopping/stopped/failed/blocked、StopBuildID、Pod UIDs、attempt、next retry、
   最后错误和遗留列表。支持：
   - 并发重放：进程内互斥 + 持久状态幂等；
   - 重启续作：新进程读取同一状态并继续观察/重试；
   - 有界退避：指数退避上限 5 分钟；
   - 失败可见：Status、状态 ConfigMap 和结构化日志（逐 workspace 错误）；
   - 状态租约：使用 controller 既有 leader Lease，并在状态中记录 holder/到期时间，
     重启交接有界。
7. 不删除 PVC/PV/Pod/Deployment，不修改 Home、DAV/Secret 或其他用户；不触碰共享
   builder RoleBinding。也不扩张任何全局 Pod DELETE webhook。

### Admission 与实际清退兼容

- PreSecurity 阶段不再提前把任意 exchange claim 当作“缺少约束”拒绝，避免 Policy 前误拒绝
  合法 exchange workspace；post-decision 仍严格执行真实 constraints。
- revoked 阶段仍拒绝新挂载/新绑定；对已有的 workspace Deployment/Pod UPDATE，仅在
  oldObject 和新 object 都是同一 exchange 挂载形态（`/exchange`、`subPath=files`、
  主容器唯一挂载、UID/GID/代次标签按原 build 代次校验）时放行 stop/缩容/绑定元数据
  更新。删除可靠地保留为受信控制器路径，新挂载仍被拒绝。

### Coder 客户端

在既有 `expiry.CoderClient` 增加 `Workspace(ctx, id)`（返回 owner_id/latest_build）和
`SuspendUser(ctx, id)`（官方状态暂停接口），并补 HTTP 测试。`CoderClient` 仍由
`expiry.NewCoderClient` 构造，专用 offboard token 只由启动配置加载。

## 验证

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd services/lab-runtime && go test ./... -count=1)
git diff --check ac88198c
# 已提交版本读取各工作树 HEAD
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh
bash /home/jay1an/coder/development/scripts/review/r50/pilot.sh --lifecycle
bash /home/jay1an/coder/development/scripts/review/r50/combine.sh
```

结果：

```text
go test ./... -count=1                 PASS
git diff --check ac88198c               PASS
pilot.sh                               PASS
pilot.sh --lifecycle                   PASS
combine.sh                             PASS
```

新增/保留的 offboard 测试覆盖：默认关闭、有效撤权代次确认、旧 Pod 挂载阻塞与退避、
Coder 全账号暂停仅 UUID、DAV/bootstrap/其他 owner 报告、无关 Home/普通工作区、观察失败、
错误 owner/最新 build、重启续作、状态租约、并发重放、挂载重建、多次运行无重复停机、
Coder stop-transition build ID 变化、revoked stop/缩容与拒绝新挂载。中央脚本结果与上一轮
一致（`TestR50Pilot`、`TestR50PilotWorkspace`、`TestR50PilotClaimLifecycle`、
`TestR50Combined`、`TestR50CombinedNoMount` 及 7 个 Python 检查全部通过）。

## 未测边界与风险

- 这是本地模拟测试：Policy/Kube/Coder 均在测试中使用 fake；没有连接真实 Coder、
  Keycloak、Kubernetes 集群、Longhorn/CSI、NAS 或真实账号。没有实际执行停机、暂停用户、
  写 ConfigMap、加载真实 token 或发布。
- 真实 Coder 的 `latest_build` 在 stop transition 后的 ID/状态、owner API 字段和
  status suspend 返回体需要现场确认；本轮测试模拟了 stop build ID 变化和 owner 冲突。
- `exchange-offboard` 通过既有 controller leader 选主和状态 lease 保护；真实多副本
  leader 交接、ConfigMap 并发写、Coder API 限流/超时和旧 Pod 卡死仍需现场演练。
- 当前配置没有绑定真实账号（默认关闭）；生产启用前必须由统筹提供单一测试账号、专用
  Coder 写 token、最小权限和预检证据，不能用共享 builder 或直接学生账号做禁用演练。
- 现有 runtime RBAC 已有 namespaces/pods get/list 和 configmaps/leases 权限，因此无需
  增加 Kube 权限；若部署清单没有挂载专用 token 或没有该 ConfigMap 权限，执行器会失败
  并保持可见失败，不会执行不确定的停机。

## 对接与回退

- 对接：Policy desired 必须是精确单一 owner/storage 的 revoked 代次；controller 必须
  已把 revoked 注解写入 namespace；Coder 需要专用停机和按 UUID 暂停权限；W1/W4 的
  DAV/初始化遗留只报告，不在此执行器删除。真实启用前由统筹完成现场服务端验证与单账号
  预检。
- 回退：撤销 `cf84307a` 及本报告提交回到 `ac88198c`，默认关闭时无行为变化。任何已
  触及的真实 workspace 仅被 stop，不会自动删除 PVC/卷/Home；若已经执行过现场停机，
  先查询并保留数据，按运维流程恢复工作区或由授权流程重新开启，不能删除卷作为回退。
