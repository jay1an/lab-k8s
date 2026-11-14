# CODER-ACCESS-R5：固定 v2.38.7 的工作区与原生连接适配

状态：R5F 修订版实现为 `services/lab-policy/internal/coderaccess`（新增包），**未修改** Policy 命令入口、
`httpapi`、`internal/coder`、`go.mod`、Runtime、Portal 或共享契约。生产接线由 W2 在共同 ref 完成。

## 1. 目标与边界

- 官方 Coder 继续提供 Server/Agent/CLI、PTY、SSH、应用代理与桌面 IDE 登录流程。
- Lab Portal 只做**只读**展示与“跳到官方入口”，不实现 WebSocket 终端、不 iframe、不 fork。
- 本包只回答两个问题：本人有哪些工作区；某个本人工作区的六种连接现在能不能用、用哪种方式进入。

## 2. 构造与配置要求（交给 W2 接线）

```go
reader, err := coderaccess.New(coderaccess.Config{
    APIBaseURL:  u,        // 内部 API，例如 https://coder.lab.internal:18443（绝不下发）
    AccessURL:   a,        // 对外主站，必须 https，例如 https://coder.lab.internal
    AppHostname: "*.apps.lab.internal", // 子域应用通配；为空则子域应用一律不可直接访问
    Token:       s,        // 只读服务 token（Coder API token），只在后端
    TerminalPath: "/{owner}/{workspace}/terminal", // 可覆盖，见 §5
    Timeout:     10 * time.Second,
    Now:         clock,    // 测试注入
})
```

### 2.1 校验规则（R5F 修订）

| 字段 | 要求 |
| --- | --- |
| `APIBaseURL` | 绝对 `http(s)`、host 非空、**不允许 userinfo / query / fragment** |
| `AccessURL` | 必须 `https`、必须是 origin（不允许 path / query / fragment / userinfo） |
| `AppHostname` | 为空或 `*.` + 合法 DNS 名；不允许路径/端口拼接 |
| `TerminalPath` | 以 `/` 开头、不得 `//` 或含 `://`、必须含 `{owner}` 与 `{workspace}`、长度受限 |
| `Token` | 非空 |

构造失败即配置错误，W2 应映射为 `503 UNAVAILABLE`，不能当作“用户未登录”。

### 2.2 凭据与重定向（R5F 修订）

- token 只写 `Coder-Session-Token` 请求头，永不进入输出、错误、重定向请求。
- **不跟随重定向**：默认 client 与注入的 client 都设置 `CheckRedirect` 直接拒绝；
  3xx 一律按依赖故障处理。注入 client 时**复制**而非修改，调用方共享 client 的重定向策略保持原样。
- 响应体上限 8 MiB，超过即依赖故障（不截断）。
- 超时：默认 10s；注入 client 未设超时时补上，已有超时保持不变。
- 错误信息不回显上游正文、内部 URL 或 token。服务端 401/403 视为**服务凭据失败**（→ 503），
  不是用户会话失效（→ 401）。

### 2.3 错误分类（供 W2 映射 HTTP 状态）

| 哨兵 | 含义 | 建议状态 |
| --- | --- | --- |
| `ErrInvalidRequest` | 非法 limit（不在 1–100）、伪造/越界 cursor、缺参数 | 400 |
| `coder.ErrNotFound` | 工作区不存在或不属于本人 | 404 |
| `ErrUpstream` | 重定向、超限、坏 JSON、缺字段、5xx、服务凭据失败 | 503 |

合法空列表（`workspaces: []` 且 `count: 0`）才是空结果；`{}`、缺字段、`count < len(items)`、
对象缺 `id/owner_id/owner_name/name/latest_build.status` 一律依赖故障。

## 3. 两个方法

```go
ListOwn(ctx, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error)
ConnectionsOwn(ctx, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
```

`ownerID` 只来自 W2 已核验的身份。实现要点的取舍：

- **列表**：先 `GET /api/v2/users/{ownerID}` 取用户名（同时核对返回 `id` 等于 ownerID），
  再以 `q=owner:"<username>"` + `limit/offset` 查询 `GET /api/v2/workspaces`；
  **逐项再核对 `owner_id`**，不匹配的行直接丢弃，绝不透传。上游按 owner 过滤只是便利，不是授权。
- **cursor**：`base64url("w1:<offset>")`，长度有界、只接受本服务产生的格式；伪造/越界直接 400，
  不会被当作 offset=0。
- **详情**：`GET /api/v2/workspaces/{id}`，核对 `owner_id`；不匹配返回 `coder.ErrNotFound`
  （不泄露“别人的工作区存在”）。
- **超时/5xx/坏 JSON**：返回错误（W2 → 503），不返回空列表——空列表只在真实查询成功后返回。

## 4. 六种连接的判定

| kind | 可用条件 | 输出 |
| --- | --- | --- |
| `terminal` | running + agent connected + 单 agent | `direct`，官方终端路由 |
| `jupyterlab` | 同上 + 模板 app `jupyterlab` 存在、非 hidden/external/command、share=owner、health 为 `healthy` 或 `disabled` | `direct`，子域 URL（优先 `subdomain_name`） |
| `vscode_web` | 同上 + app `code-server` | `direct`，路径 URL |
| `vscode_desktop` | running + agent connected | `handoff` + `official_handoff_required`（见 §6） |
| `ssh` | running + 至少一个 agent connected | `instruction`，`coder ssh <workspace>` |
| `ports` | running + agent connected | `handoff`（端口预览仍只给 owner，跳官方页） |

**health 语义（R5F 修订，依据固定源码 `site/src/modules/apps/apps.ts`）**：
`disabled` 表示“模板没有配置健康检查”，应用是已安装的 → 视为可用；
`healthy` → 可用；`initializing` → `starting/app_starting`；`unhealthy` → `unavailable/app_unhealthy`；
**缺失或未知 health → `unavailable/capability_unknown`（失败关闭）**，不再默认 ready。
`hidden`、`external`、`command` 型应用、非 owner share 与多 agent 的判断同时保留。

状态/原因：`stopped`→`workspace_stopped`、`starting`→`workspace_starting`、
`stopping`→`workspace_stopping`、`failed`→`workspace_unavailable`、
agent connecting→`agent_connecting`、disconnected→`agent_disconnected`、
多 agent→`agent_selection_required`（SSH 仍可用）、
app 缺失→`app_not_configured`、initializing→`app_starting`、unhealthy→`app_unhealthy`、
非 owner 共享 / external / 无法安全构造 URL→`safe_target_unavailable`。

**不把 raw `app.url` 当作可连接证据**：链接只由已验证的 owner/workspace/agent/slug 与配置的
AccessURL/AppHostname 拼出；任何组件不满足 `[A-Za-z0-9-]`（slug 限 `[a-z0-9-]`）就不出链接。
多 agent 时除 SSH 外一律交回官方页面，避免“一个 connected agent 证明所有 IDE 可用”。

## 5. 与固定版本源码的差异（重要）

| 项 | 冻结契约示例 | 固定 v2.38.7 源码 | 本实现 |
| --- | --- | --- | --- |
| 终端路由 | `/@owner/workspace.agent/terminal` | **一致**：`site/src/modules/apps/apps.ts` 的 `getTerminalHref` 生成 `/@${owner}/${workspace}.${agent}/terminal`；React 路由 `/:username/:workspace/terminal` 只是匹配器，`TerminalPage` 会剥掉 `@` | 默认用原生规范入口，`TerminalPath` 可覆盖 |
| 子域应用 | `jupyterlab--main--ws--owner.apps.example` | `db2sdk.AppSubdomain` 对普通 app **省略 agent**（`<slug>--<workspace>--<owner>`），且 API 返回 `subdomain_name` | 优先使用并校验 `subdomain_name`，缺失才按 slug--workspace--owner 构造 |
| 路径应用 | 未在示例出现 | `WorkspaceApp.Subdomain=false`，路径代理 | `/@owner/ws.agent/apps/<slug>/`（**待现场核对**） |
| 桌面 VS Code | `coder_handoff` | `site/src/modules/apps/apps.ts` 使用 `$SESSION_TOKEN` 占位符做动态登录 | 只做 handoff，未尝试拼接 token |

标为“需现场核对”的两项（终端路由、路径应用 URL）在得到真实候选环境验证前，不应宣称直达链接已通过。

## 6. 桌面 VS Code 为什么不是一键

固定版本的桌面客户端连接依赖官方页面触发的**短时凭据交接**（源码中 `SESSION_TOKEN_PLACEHOLDER`
会被运行期替换）。后端无法在不接触用户会话的前提下安全生成该 URI，浏览器也不应拿到
`$SESSION_TOKEN` 或长期 Cookie。因此本轮：

- `vscode_desktop` 固定返回 `handoff / coder_handoff / official_handoff_required` + 官方工作区页；
- 页面文案应写“前往 Coder 连接”，用户仍需在原生页点击对应按钮；
- **不宣称已从 Portal 一键连上桌面 VS Code**。

若后续统筹确认固定版本存在可安全调用的公开交接接口，再单独评审替换。

## 7. 模板核查结论

`deploy/coder-pilot/workspace/main.tf` 现有两个 `coder_app` 已满足本适配器需要：

- `jupyterlab`：`subdomain = true`、`share = "owner"`、loopback 18888、healthcheck 存在；
- `vscode_web`：`subdomain = false`、路径代理、`share = "owner"`、loopback 13337、healthcheck 存在；
- 终端/桌面 VS Code/SSH 走原生 Agent 入口，无需模板改动。

**未做模板修改**：没有发现影响连接的实际缺陷，且 R4 的 gate/标签/UID/GID/Home/停止释放语义保持原样。
部署侧要求（不是模板变量）：子域应用需要 Coder 配置 wildcard access URL；`vscode_web` 的
code-server 需按现有 `enable_vscode_web` 开启。

## 8. 兼容矩阵

| 能力 | 源码核对 | HTTP 模拟 | 官方候选待实测 |
| --- | --- | --- | --- |
| 工作区列表/分页/owner 过滤 | ✅ `codersdk/workspaces.go` | ✅ httptest | 真实 Coder |
| agent 状态与多 agent | ✅ `workspaceagents.go` | ✅ | 真实 agent |
| app health/subdomain/external/share | ✅ `workspaceapps.go` | ✅ | 真实 app |
| 终端路由 | ✅ `getTerminalHref` 调用链 | ✅ | 真实 PTY/重连 |
| 子域/路径应用 URL | ✅ 子域（`AppSubdomain` + `subdomain_name`）；路径待核对 | ✅ | 真实 wildcard/DNS/TLS |
| 桌面 VS Code 交接 | ✅ 动态 token 流程存在 | ✅（handoff） | 用户在原生页点击 |
| SSH 命令 | ✅ 官方 CLI | ✅ | 真实 SSH |
| 端口预览 owner-only | 契约 | ✅（handoff） | 真实代理 |

模拟通过**不能**证明 PTY、IDE、浏览器登录、WebSocket 或代理链路真实可用。
