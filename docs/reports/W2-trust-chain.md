# W2 可信身份与工作区绑定链路（源码证据）

固定上游：Coder `v2.38.7`，归档 `assets/coder-cluster/coder-v2.38.7.tar.gz`
（SHA-256 前缀 `068ee020…b741a4`，`build.sh` 校验）。本文所有行号均指该归档解包后的源码。

核对方式：把归档解包到被忽略的 `upstream/` 目录，逐处阅读 handler、中间件与 builder，
再用 `grep` 枚举全部构建创建点。**未修改、未部署、未连接数据库。**

---

## 1. 结论先行

| 问题 | 结论 |
| --- | --- |
| 真实会话能否得到不可伪造的 Coder UUID | 能。`apiKeyMiddleware` 从 cookie / 头解析 API key，`httpmw.APIKey(r).UserID` 即不可变 UUID |
| 用户能否通过原生 API/CLI/网页绕过新页面 | 不能，只要在服务端拦截。三者走同一组 handler |
| 构建创建是否只有一个入口 | **不是，有 4 个**。因此 gate 放在 `wsbuilder` 层，而不是 HTTP 层 |
| 公共 Provisioner SA 是否足够作为身份 | **不够**。SA 对所有用户 Namespace 有写权限，无法区分学生 |
| 用户能否伪造 owner / namespace / tier | 不能，这些字段均由服务端从数据库读出；但**模板参数**来自请求，必须服务端重算 |
| 工作区规格从哪来 | 模板版本的 rich parameters（`cpu`/`memory`/`gpu_count`/`scratch_gib`），按 `请求值 → 上次构建值 → 默认值` 解析 |

---

## 2. 会话 → UUID

**路由**：`coderd/coderd.go:1833` 起，`/workspaces` 子树整体挂 `apiKeyMiddleware`：

```go
r.Route("/workspaces", func(r chi.Router) {
    r.Use(apiKeyMiddleware)
    ...
    r.Route("/{workspace}", func(r chi.Router) {
        r.Use(httpmw.ExtractWorkspaceParam(options.Database))
        ...
        r.Route("/builds", func(r chi.Router) {
            r.Post("/", api.postWorkspaceBuilds)
        })
```

**主体提取**：`coderd/httpmw/apikey.go:93`

```go
func APIKey(r *http.Request) database.APIKey {
    key, ok := APIKeyOptional(r)
    if !ok { panic("developer error: ExtractAPIKey middleware not provided") }
    return key
}
```

`database.APIKey.UserID` 是 `users.id`（UUID），在登录时签发，之后不可由客户端改写。
用户名/邮箱只用于登录查找（`deploy/coder-pilot/cluster-dashboard/local-accounts.patch` 改的是查找字段，
不改主键语义）。

**会话即 API key**：`LoginWithPassword` 返回的 `SessionToken` 存入 `CoderSessionToken` cookie，
`ExtractAPIKeyMW` 同时接受 cookie 与 `Coder-Session-Token` 头。因此网页、CLI、直接 REST 三者
的身份来源是同一个，没有“网页登录了但 API 不认”的旁路。

**用户创建**：`coderd/workspaces.go:493 postUserWorkspaces`

```go
apiKey := httpmw.APIKey(r)
...
w, err := createWorkspace(ctx, aReq, apiKey.UserID, api, owner, req, &createWorkspaceOptions{...})
```

`initiatorID = apiKey.UserID`，`owner` 来自组织成员参数或 `mems.User`，**不来自请求体**。

---

## 3. 四个构建创建点（必须全部覆盖）

`grep -rn "wsbuilder.New(" --include=*.go coderd/`（排除测试）得到：

| # | 位置 | 触发场景 |
| --- | --- | --- |
| 1 | `coderd/workspacebuilds.go:498`（`postWorkspaceBuildsInternal`） | 网页 / CLI / REST 的 start、stop、restart、update、delete |
| 2 | `coderd/workspaces.go:828`（`createWorkspace` 事务内） | 新建工作区的首个 start 构建 |
| 3 | `coderd/autobuild/lifecycle_executor.go:357,376` | autostart / autostop 定时任务 |
| 4 | `coderd/wsbuildorchestrator/wsbuildorchestrator.go:494` | 编排产生的 child build（父子构建） |

**只有 4 个**。运维、任务、prebuild 认领最终都落到其中之一。

因此：只包 HTTP handler 会漏掉 3、4；只包 `postWorkspaceBuildsInternal` 会漏掉 3、4 与新建工作区。
**gate 放在 `wsbuilder.Builder.buildTx()` 内、`getParameters()` 之后**，一次覆盖全部 4 条路径，
且拿到的是**最终生效规格**，不是请求里的原始参数。

---

## 4. 为什么必须在 `buildTx` 内判定规格

`coderd/wsbuilder/wsbuilder.go:303 Build()` 把实际构建包在 `database.ReadModifyUpdate` 里
（RepeatableRead + 重试），`buildTx()` 依次做 `authorize`（RBAC）、模板版本匹配、任务状态、
usage、运行中构建检查，然后才解析参数。

参数解析（`coderd/wsbuilder/wsbuilder.go:887-918` + `codersdk/richparameters.go:195 ValidateResolve`）：

```
provided value (request.RichParameterValues / preset)
  → previous build value (仅当 !ephemeral)
  → template default
```

`ValidateResolve` 还强制 `mutable=false` 的参数不得改值。

**这意味着：**

- `POST /builds` 的 body 可能**不带**参数（例如 `coder restart`），规格来自上次构建；
  在 HTTP 层看请求体得到的是空值，会误判。
- 模板默认值变化、preset、immutable 校验都会改变最终规格；HTTP 层重算必然与 Coder 分叉。
- 所以规格必须在 `getParameters()` 之后取，那里的 `parameterValues` 就是 provisioner 将收到的值。

`getParameters()` 的产物同时写入 `workspace_builds` 与 `workspace_build_parameters`，bridge 登记绑定时
用的是同一份值，**不存在“判定用 A、创建用 B”的窗口**。

### 4.1 事务内调用的取舍（明确记录）

`buildTx` 在事务内，调用 lab-policy 会短暂持有事务。取舍：

- lab-policy 与 Coder 同节点、loopback 调用，P99 目标 < 5ms；超时 300ms。
- 事务是 RepeatableRead 且短，构建创建是低频事件（不是每请求）。
- 优于在 HTTP 层复制参数解析逻辑（会分叉，产生真实越权窗口）。

缓解措施：客户端超时 + 熔断（连续 5 次失败后 30s 内直接 fail closed，不再重试）；
lab-policy 不可用 → `503`，build 不创建。

**重试安全**：`ReadModifyUpdate` 会在序列化冲突时重跑 `buildTx`。`build_intent_id` 必须在
`Build()` 进入 `ReadModifyUpdate` **之前**生成（新增字段），保证重试时幂等键不变，
lab-policy 返回同一预留，不重复扣额度。

---

## 5. 真实规格 → 预留 → 绑定

```
buildTx()
  ├─ authorize(RBAC)                       ← 保留，不动
  ├─ checkTemplateVersionMatchesTemplate()
  ├─ checkTemplateJobStatus()
  ├─ checkUsage()
  ├─ checkRunningBuild()
  ├─ getParameters()                       ← 得到 effective spec
  ├─ ★ policy gate（新增）
  │    POST /internal/v1/admission/workspace-build
  │      subject_id   = b.initiator（来自 API key）
  │      workspace_id = b.workspace.ID
  │      owner_id     = b.workspace.OwnerID
  │      template_id / template_version_id
  │      spec         = parse(cpu, memory, gpu_count, scratch_gib)
  │      build_intent_id（事务外生成）
  │    ← allow + reservation_id，或业务错误（直接返回 BuildError）
  ├─ 创建 workspace_build / provisioner_job
  └─ 事务提交后：
       POST /internal/v1/reservations/{id}/commit
       POST /internal/v1/bindings
     事务失败 / 进程崩溃：
       release 预留（同步补偿），或由 600s 超时清扫兜底
```

**为什么 commit 在事务提交后**：如果先 commit 再失败，账本会多记一份占用；如果事务回滚但已 commit，
则需要对账修复。选择“先预留、后 commit”：崩溃时最多留下一个 `RESERVED`，由超时清扫回收，**不会多扣**。

---

## 6. 命名空间：由 W2 决定，W3 照此创建

当前 `deploy/coder-pilot/workspace/main.tf` 把 `namespace = "lab-coder-pilot-ws"` 写死，所有工作区共用。
W3 会改为每用户 Namespace。为避免 W2/W3 各算一套，**命名函数由 W2 定义并冻结**：

```
namespace(coder_user_id) = "lab-ws-" + lower(hex(uuid))[0:8]
```

- 纯函数、可由 Terraform 复算：
  `"lab-ws-${substr(replace(data.coder_workspace_owner.current.id, "-", ""), 0, 8)}"`
- 碰撞由 lab-policy 在登记绑定时检测：同 namespace 不同 `coder_user_id` → `409 CONFLICT` + 告警。
  8 hex = 32 bit，首期几十个用户碰撞概率可忽略；若扩容，改为 12 hex 需同时改 W3 与迁移脚本。
- binding 里保存实际 namespace；W3 的 admission webhook 以 binding 为准，不以 Pod 标签为准。

---

## 7. 模板 → 池：白名单，未知即拒绝

`resource_pools.template_ids` 由管理员配置，把 `template_id` 映射到 `cpu|gpu-standard|gpu-premium`。
gate 取 `workspace.TemplateID`（数据库字段，非请求体）：

- 命中白名单 → 得到池；
- 未命中 → `403 ACCESS_DENIED`，`details.reason=template_not_allowed`，**fail closed**。

这样即使模板可见性没管住，用户也只能落到已登记的模板上。模板编辑权限仍由 Coder 的 RBAC
限制在管理员（`Template Admin`）。

---

## 8. 绕过路径逐条核对

| 绕过路径 | 拦截点 | 结果 |
| --- | --- | --- |
| 原生网页选 Premium 模板 | `buildTx` gate → 池 `open=false` / 无资格 | `422 NO_CAPACITY` / `422 APPROVAL_REQUIRED` |
| `coder create --template lab-gpu-premium` | 同一 gate（`createWorkspace` → `buildTx`） | 同上 |
| 直接 `POST /api/v2/users/{me}/workspaces` | 同上 | 同上 |
| `POST /workspaces/{ws}/builds` 改参数扩大规格 | 参数不可变 → `400`；可变参数走 gate 重算 | 拒绝或按新规格重新判定 |
| 篡改 owner | `owner` 由服务端从 DB/组织成员取，请求体无此字段 | 无效 |
| 伪造 namespace | 模板变量不是请求参数；namespace 由 W2 命名函数 + W3 模板决定 | 无效 |
| 复制 grant-id 给别的用户/工作区 | Grant 绑定 `subject_id` + 可选 `workspace_id` + 次数/并发 | `403` / `409` |
| 重启已过期授权的工作区 | `buildTx` 每次 start 都重新判定，`state=EXPIRED` | `409 GRANT_EXPIRED` |
| autostart 绕过 | 同一 `wsbuilder` gate | 拒绝或按当前资格判定 |
| 直接 `kubectl apply` Pod | W3 admission webhook 读 binding + snapshot | 拒绝（W3 范围） |
| 用户自报 tier 标签 | 标签仅展示；判定只读 lab-policy DB | 无效 |

---

## 9. 已知限制与未验证项（不写成通过）

1. **未做运行时联调**。本地没有 Postgres 实例（无 sudo、无 docker），`coderdtest` 需要真实 PG。
   本文的链路是**源码级证明**；运行级验证需要统筹分配测试库或允许在隔离命名空间起 PG。
2. **未编译完整 Coder**。离线工具链是 Mac arm64（`go.tar.gz`/`node.tar.gz` 均为 Mach-O arm64），
   已改用 go1.26.10 linux/amd64；完整构建还需 Node 24.14.0 linux/amd64，未安装。
   bridge 的 Go 代码可独立 `go build`，但“打进 Coder 二进制”由统筹接线后验证。
3. **`wsbuildorchestrator` 的父子构建**语义（child 复用 parent 已授权）需要在运行级确认：
   child build 的 `initiator` 是否为 parent 的 initiator。源码显示 `initiatorID` 由调用方传入，
   若为系统身份，gate 需按 `workspace.OwnerID` 判定而非 `initiator`，并在报告中标注。
4. **autobuild** 的 initiator 是系统（`uuid.Nil` 或 owner）。gate 需区分“用户发起”与“系统为 owner 发起”，
   后者按 `workspace.OwnerID` 的资格判定，不能因系统身份放行。
5. 模板参数名 `cpu`/`memory`/`gpu_count`/`scratch_gib` 是当前模板的事实标准；W3 若改名，gate 的
   解析器需同步（配置项 `template_param_map`，未知参数名 → 拒绝）。

---

## 10. 复核命令

```sh
# 1. 四个构建创建点
grep -rn "wsbuilder.New(" --include=*.go coderd/ | grep -v _test.go

# 2. 路由与中间件
sed -n '1833,1875p' coderd/coderd.go

# 3. 主体提取
sed -n '93,101p' coderd/httpmw/apikey.go

# 4. 参数解析顺序
sed -n '/func (r \*ParameterResolver) ValidateResolve/,/^}/p' codersdk/richparameters.go

# 5. 构建事务与重试
sed -n '303,340p' coderd/wsbuilder/wsbuilder.go
```
