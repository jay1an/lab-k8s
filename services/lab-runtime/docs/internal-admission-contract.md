# 内部准入/投影契约（草案 v0，待 W2 与统筹冻结）

状态：**草案**。W3 按 `docs/coordination/CONTRACT.md` 的字段与语义编写，等 W2 的 OpenAPI 冻结后
再对齐路径与鉴权方式。本文只描述 W3 需要的最小接口，不构成新的权限数据源：所有业务状态由 W2 独占。

## 1. 期望状态快照

`GET /internal/v1/runtime/desired-state`（W2 提供，W3 只读）

```json
{
  "version": 1,
  "generated_at": "RFC3339",
  "provisioner": {"namespace": "lab-coder-pilot", "service_account": "coder", "cluster_role": "lab-runtime-provisioner"},
  "coder": {"namespace": "lab-coder-pilot", "service_port": 18443, "service_label": "coder"},
  "users": [{
    "user_id": "uuid",
    "username": "string",
    "status": "active|suspended",
    "tier": "basic|gpu|advanced",
    "quota": {"cpu_millicores": 0, "memory_bytes": 0, "gpu_total": 0, "gpu_standard": 0, "gpu_premium": 0, "pods": 0, "ephemeral_storage_bytes": 0},
    "home": {"claim": "string", "volume": "string", "ready": true},
    "scratch": {"storage_class": "string", "max_gib": 0},
    "workspaces": [{"id": "uuid", "state": "running|stopped"}]
  }]
}
```

约束：

- `version` 目前只接受 `1`；未知字段一律拒绝（防止双方字段漂移被静默忽略）。
- `gpu_total == gpu_standard + gpu_premium`。
- `home.claim` 必须由 W1 登记，缺失时该用户无法创建 Namespace。
- 快照是**期望状态**，不是事件流；控制器按快照做幂等投影。

## 2. 准入判定

`POST /internal/v1/admission/decide`（W2 提供，W3 调用）

请求：

```json
{
  "api_version": "lab.internal/v1",
  "kind": "AdmissionDecisionRequest",
  "subject": {"user_id": "uuid", "namespace": "coder-u-uuid", "workspace_id": "uuid"},
  "request": {
    "uid": "admission uid", "operation": "CREATE|UPDATE", "kind": "Deployment",
    "name": "coder-...", "pool": "cpu|gpu-standard|gpu-premium",
    "cpu_millicores": 0, "memory_bytes": 0, "ephemeral_storage_bytes": 0,
    "gpu_count": 0, "gpu_model": "Tesla-T4",
    "containers": 1, "init_containers": 0, "pod_labels": {}
  }
}
```

响应：

```json
{
  "allow": true,
  "code": "ACCESS_DENIED|APPROVAL_REQUIRED|QUOTA_EXCEEDED|HOME_NOT_READY|GRANT_EXPIRED|STORAGE_UNAVAILABLE|NO_CAPACITY",
  "reason": "human readable, English",
  "decision_id": "audit correlation id",
  "constraints": {
    "volume_claims": ["home-alice", "datasets", "models"],
    "storage_classes": ["scratch-local"],
    "gpu_models": ["Tesla-T4"],
    "pools": ["cpu", "gpu-standard"],
    "max_cpu_millicores": 8000,
    "max_memory_bytes": 34359738368,
    "max_gpu": 1,
    "scratch_max_bytes": 214748364800
  }
}
```

语义：

- `subject` 由 W3 从受管 Namespace 的标签与服务端记录推导，**不接受工作负载自带字段**。
- `allow=false` 时 `code` 必填；`allow=true` 时不得带 `code`。
- `constraints` 为空列表表示该维度不额外限制（固定规则仍然生效）。
- 该接口**必须无副作用**：不得扣减预留或改写 Grant。准入会被重试、DryRun 或被其它控制器拒绝。
- 超时由 W3 控制（默认 4s，webhook `timeoutSeconds: 5`）；超时/5xx/解析失败一律按失败关闭处理。

## 3. 状态回报

`POST /internal/v1/runtime/namespaces`（W2 接收，W3 推送）

```json
{
  "api_version": "lab.internal/v1",
  "kind": "NamespaceStatusReport",
  "reported_at": "RFC3339",
  "statuses": [{"user_id": "uuid", "namespace": "coder-u-uuid", "tier": "gpu", "suspended": false, "ready": true, "applied": 6}]
}
```

`ready=true` 表示该用户的全部投影对象已成功 server-side apply；不表示 Pod 已调度。

## 4. 待冻结事项

1. 路径前缀与鉴权方式（当前按 `/internal/v1/...` + bearer token 假设）。
2. `constraints` 是否需要覆盖 `priority_class`、`image` 白名单。
3. 决策接口的批量模式（一次 AdmissionReview 可能需要多对象判定时的性能）。
4. 快照推送 vs 拉取：当前实现支持 HTTP 拉取与本地文件两种，便于隔离测试。
