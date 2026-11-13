# W2 第二轮：不修改 Coder 源码的可信链路证明

依据 `ADR-002-OFFICIAL-CODER.md`：官方 Coder 成品 + 公开 API + 受控模板 + 独立 Lab 服务。
本文证明在没有 `wsbuilder` hook、没有自报 owner 标签的前提下，仍能建立
「真实会话 → UUID → owner/Workspace/build/spec → Grant/Reservation → K8s 只读准入」的关联。

固定上游：`v2.38.7` 归档（SHA-256 `068ee020…b741a4`）。行号指该归档解包后的源码。
**未修改、未编译、未部署。**

---

## 1. 结论

| 问题 | 结论 | 依据 |
| --- | --- | --- |
| 能否在不改源码的情况下拿到不可伪造的会话主体 | 能 | `GET /api/v2/users/me` 由 Coder 的 `apiKeyMiddleware` 保护 |
| 能否知道一次 build 的稳定标识 | 能 | provisioner 给 Terraform 注入 `CODER_WORKSPACE_BUILD_ID` |
| 能否核对 build→workspace→owner | 能 | `GET /api/v2/workspacebuilds/{id}`、`GET /api/v2/workspaces/{id}` |
| 能否拿到该 build 的真实规格 | 能 | `GET /api/v2/workspacebuilds/{id}/parameters`（rich parameters） |
| 原生 UI/API/CLI 是否覆盖 | 是 | 它们都最终生成 build，每次 build 都执行模板 |
| 停止是否会被误拦 | 不会 | stop 不调用 `workspaces/admit`，释放走观测后的 `released` |
| 绕过模板直接建 Pod | K8s admission 用 binding 拒绝（W3） | 见 §6 |

---

## 2. 会话 → UUID

`coderd/coderd.go:1785` 起：

```go
r.Route("/me", func(r chi.Router) {
    ...
})
```

Lab API 收到用户的 `Coder-Session-Token`（cookie 或头）后，把它原样转发给
`GET /api/v2/users/me`，**只接受 200**，取响应 `id`。这是 Coder 自己的中间件解析的结果，
不是 Lab API 的推断。

- 请求体、`X-User-Id`、`X-Lab-Subject`、query 参数里的用户标识一律忽略。
- 401/403/超时一律按未认证处理，不降级为匿名。

---

## 3. build → workspace → owner → 模板版本

### 3.1 稳定 build id

`provisioner/terraform/provision.go:373,379`：

```go
"CODER_WORKSPACE_ID="+metadata.GetWorkspaceId(),
...
"CODER_WORKSPACE_BUILD_ID="+metadata.GetWorkspaceBuildId(),
```

这两项由 **Coder 服务端**注入到 Terraform 进程环境，模板作者无需自造，用户也无法通过参数覆盖。
helper 因此可以拿到本次 build 的真实 ID。

### 3.2 交叉核对

Lab API 用**自己的**服务账号（不是 helper 的）调用：

| 调用 | 取用字段 | 用途 |
| --- | --- | --- |
| `GET /api/v2/workspacebuilds/{build_id}` | `workspace_id`、`template_version_id`、`transition` | 确认 build 属于该 workspace，且版本匹配 |
| `GET /api/v2/workspaces/{workspace_id}` | `owner_id`、`template_id` | 确认 owner 与模板白名单 |
| `GET /api/v2/workspacebuilds/{build_id}/parameters` | `cpu`、`memory`、`gpu_count`、`scratch_gib` | 重算规格 |

路由：`coderd/coderd.go:1833`（`/workspaces`）、`:1842`（`GET /{workspace}`）、
`:1883`（`GET /workspacebuilds/{build}`）；参数端点见 `coderd/workspacebuilds.go:1008`。

**规格以官方参数接口为准**：helper 自报的 spec 只用于展示或对比，不一致时以 Lab API 重算的值
写入预留与绑定。这样即使模板被篡改或 helper 版本漂移，也不会产生与 Coder 实际参数不一致的授权。

---

## 4. helper 的调用时序

```
Terraform apply 开始
  ├─ data "external" "lab_policy_admit"
  │    command = lab-policy-helper admit
  │    query   = { owner, workspace_id, build_id, template_id, template_version_id }
  │    └─ helper 读 CODER_WORKSPACE_ID / CODER_WORKSPACE_BUILD_ID
  │       POST /internal/v1/workspaces/admit  (Bearer, role=provisioner)
  │       ← allow + reservation_id + spec_revision，或业务错误
  │       非 200 → helper 退出非 0 → apply 失败 → build 失败
  │
  ├─ 正常的 coder_agent / kubernetes_deployment / PVC 资源
  │
  └─ data "external" "lab_policy_bind"（apply 后）
       POST /internal/v1/workspaces/{id}/binding
       ← 201（失败只告警，不阻断已创建的工作区）
```

`build_intent = hex(sha256(build_id))`：
- 同一次 build 的重试（Terraform 重跑、provisioner 重启）得到同一 intent → 同一预留，不重复扣额度。
- 不同次 build（用户再次 start/update）build_id 不同 → 独立预留，不会永久复用。

---

## 5. 覆盖与失败关闭

| 路径 | 机制 |
| --- | --- |
| 原生网页 Create/Start/Restart/Update | 触发 build → 执行模板 → helper |
| `coder create` / `start` / `restart` / `update` | 同上（REST 触发 build） |
| 直接调 `POST /api/v2/users/{u}/workspaces` | 同上 |
| autostart | 触发 build → helper |
| stop / delete | 不调用 admit；由观测确认 Pod 消失后 `released` |
| 直接 `kubectl apply` | 不经过 helper；W3 admission 读 binding 拒绝 |

失败关闭：

- Lab API 不可达 / 5xx / 超时 → helper 非 0 → apply 失败。**不会**“先建后补”。
- Lab API 返回业务拒绝（`APPROVAL_REQUIRED`、`QUOTA_EXCEEDED`、`HOME_NOT_READY` 等）→
  helper 把 `code` 与 `reason` 输出到 Terraform 错误，用户可见，资源不创建。
- 若模板被移除 helper：构建不再预留，但新工作区没有 binding，W3 admission 会拒绝其 Pod。
  结果是功能不可用，而不是越权。

---

## 6. 与 W3 的只读准入

W3 的 admission webhook 不调用会写库的接口：

```
POST /internal/v1/admission/decide  (Bearer, role=runtime)
  subject 由 W3 从 Namespace 的 lab.example/owner-id 与自身记录推导
  → allow/code + constraints
```

约束来源是该 workspace 的**最新 spec_revision** 绑定与用户当前有效额度。`decide` 不扣额度、
不改 Grant；重复检查 Deployment/ReplicaSet/Pod 不会重复计费。

---

## 7. 已验证 / 未验证

| 项 | 状态 |
| --- | --- |
| 路由、中间件、provisioner 环境变量、参数端点存在 | 源码核对通过（本文引用行号） |
| `apply.py` 等旧 overlay 不再作为发布依赖 | 已在 v1.1 语义中标记停用 |
| helper 与 Lab API 的真实 HTTP 往返 | **待实现后**用用户态隔离数据库验证（本轮范围） |
| 真实 Coder 实例上的端到端 | 未执行：需要候选 Coder 环境，属联合验收 |

复核命令：

```sh
grep -n "CODER_WORKSPACE_BUILD_ID\|CODER_WORKSPACE_ID" provisioner/terraform/provision.go
sed -n '1785,1800p;1833,1890p' coderd/coderd.go
sed -n '1008,1035p' coderd/workspacebuilds.go
```
