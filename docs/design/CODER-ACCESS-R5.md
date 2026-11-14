# CODER-ACCESS-R5：固定 v2.38.7 的工作区与原生连接适配

状态：实现为 `services/lab-policy/internal/coderaccess`（新增包），**未修改** Policy 命令入口、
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

校验：`AccessURL` 必须 https；`Token` 非空；`APIBaseURL` 必须绝对地址。构造失败即配置错误，
W2 应把未注入/构造失败映射为 `503 UNAVAILABLE`，不能当作“用户未登录”。

凭证处理：token 只放进 `Coder-Session-Token` 请求头；错误信息不回显上游正文、URL 或 token。
服务端 401/403 视为**服务凭据失败**（→ 503），不是用户会话失效（→ 401）。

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
| `jupyterlab` | 同上 + 模板 app `jupyterlab` 存在、health healthy、share=owner、非 external | `direct`，子域 URL |
| `vscode_web` | 同上 + app `code-server` | `direct`，路径 URL |
| `vscode_desktop` | running + agent connected | `handoff` + `official_handoff_required`（见 §6） |
| `ssh` | running + 至少一个 agent connected | `instruction`，`coder ssh <workspace>` |
| `ports` | running + agent connected | `handoff`（端口预览仍只给 owner，跳官方页） |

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
| 终端路由 | `/@owner/workspace.agent/terminal` | `site/src/pages/TerminalPage` 路由为 `/{username}/{workspace}/terminal` | 默认用源码路由，`TerminalPath` 可覆盖；**需现场核对**后再定 |
| 子域应用 | `jupyterlab--main--ws--owner.apps.example` | `WorkspaceApp.Subdomain` + 服务器 wildcard 配置 | 按此格式构造 |
| 路径应用 | 未在示例出现 | `WorkspaceApp.Subdomain=false`，路径代理 | 采用 `/@owner/ws.agent/apps/<slug>/`；**需现场核对** |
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
| 终端路由 | ✅ TerminalPage 路由 | ✅ | 真实 PTY/重连 |
| 子域/路径应用 URL | 部分（路径应用需核对） | ✅ | 真实 wildcard/DNS/TLS |
| 桌面 VS Code 交接 | ✅ 动态 token 流程存在 | ✅（handoff） | 用户在原生页点击 |
| SSH 命令 | ✅ 官方 CLI | ✅ | 真实 SSH |
| 端口预览 owner-only | 契约 | ✅（handoff） | 真实代理 |

模拟通过**不能**证明 PTY、IDE、浏览器登录、WebSocket 或代理链路真实可用。
