# W3 第五轮修订报告：凭据边界、真实应用语义与规范入口

状态（2026-11-14）：**修订完成，统筹 5 个失败探针全部通过；真实 Coder/PTY/IDE/SSH 仍未验证。**

| 项目 | 值 |
| --- | --- |
| 基线 | `coordination-round5-review-v1`（`087bf3a`） |
| 分支 | `worker/w3-round5-fixes` |
| 工作目录 | `/home/jay1an/coder/worktrees/w3-round5-fixes` |
| 独占范围 | `services/lab-policy/internal/coderaccess/`、`docs/design/CODER-ACCESS-R5.md`、本报告 |
| 未改 | Policy 命令入口/`httpapi`/`internal/coder`/`go.mod`、Runtime、Portal、共享契约、主模板 |

## 1. 先修的凭据重定向（P0）

**问题**：默认 `http.Client` 会跟随 302，并把 `Coder-Session-Token` 带到重定向目标；注入自定义 client 时同样如此。

**修复**：

- `New()` 总是返回一个 **拒绝重定向** 的 client：`CheckRedirect` 直接返回哨兵错误，3xx 响应也按依赖故障处理。
- 注入 `Config.HTTPClient` 时**复制**该 client 再设置策略，**不修改调用方共享 client**（测试断言 `shared.CheckRedirect` 仍为 nil）。
- 响应体上限 8 MiB，读到 `limit+1` 判定超限并报错，不静默截断；注入 client 未设超时时补默认超时。
- 错误只返回分类信息，不回显上游正文、内部 URL 或 token。

## 2. 配置校验漏洞

原判断 `scheme != https && host == ""` 在 `http` 或带 userinfo 时仍可通过。现改为逐项校验（设计文档 §2.1）：

- 内部 `APIBaseURL`：绝对 `http(s)`、host 非空、**不允许 userinfo/query/fragment**；
- 公开 `AccessURL`：必须 https、必须是 origin（禁止 path/query/fragment/userinfo）；
- `AppHostname`：为空或 `*.` 开头的合法 DNS 通配；
- `TerminalPath`：以 `/` 开头、禁 `//` 与 `://`、必须含 `{owner}`/`{workspace}`、长度受限；
- `Token` 非空。

## 3. 真实应用 health 语义

依据固定源码 `site/src/modules/apps/apps.ts`：

- `isWorkspaceAppEmbeddable = !hidden && !external && !command`；
- `disabled` 表示**模板没有配置健康检查**，应用本身已安装。

修复后：

| health | 输出 |
| --- | --- |
| `healthy` / `disabled` | `ready` + `direct`（`disabled` 不再报 `not_configured`） |
| `initializing` | `starting` / `app_starting` |
| `unhealthy` | `unavailable` / `app_unhealthy` |
| 缺失或未知 | `unavailable` / `capability_unknown`（失败关闭，不再默认 ready） |

`hidden`、`external`、`command` 型应用、非 owner `sharing_level`、多 agent、agent 未连接/连接中的判断全部保留。

## 4. 完整上游响应

- `GET /workspaces` 用指针字段区分“缺字段”和“合法空数组”：`{}`、缺 `workspaces`/`count`、
  `count < 0`、`count < len(items)`、对象缺 `id/owner_id/owner_name/name/latest_build.status`
  一律 `ErrUpstream`（→ 503），不再变成成功空列表。
- 合法空列表（`{"workspaces":[],"count":0}`）仍返回 `items: []`。
- 非法 limit（<1 或 >100）、伪造/越界 cursor → `ErrInvalidRequest`（W2 → 400）。

## 5. 原生 URL 字段与路由结论修正

- **子域应用**：固定源码 `coderd/database/db2sdk/db2sdk.go:AppSubdomain` 对普通（非端口）app
  **省略 agent**，格式为 `<slug>--<workspace>--<owner>`；API 同时返回权威 `subdomain_name`。
  实现改为**优先使用并校验 `subdomain_name`**，缺失才按上述规范格式构造，不再硬拼四段。
- **终端路由**：上一版结论“源码与冻结示例冲突”是错的。`site/src/modules/apps/apps.ts` 的
  `getTerminalHref` 生成 `/@${owner}/${workspace}.${agent}/terminal`；React 的
  `/:username/:workspace/terminal` 只是匹配器，`TerminalPage` 显式剥掉 `@`。现已改为原生规范入口：
  `https://<access>/@<owner>/<workspace>.<agent>/terminal`。
- 路径型应用 URL `/@owner/ws.agent/apps/<slug>/` 仍标记**待现场核对**。

## 6. 已执行检查与证据

```text
go vet ./...                                  clean（整个 lab-policy 模块）
go test ./... -count=1                        6 个包通过
go test ./internal/coderaccess/ -count=1      通过，46 个用例（含子测试）
gofmt -l internal/coderaccess                 empty
```

**统筹探针（原始文件 `scripts/review/coderaccess-r5-regressions_test.go.txt`，临时拷入后运行、运行后删除）：**

```text
--- PASS: TestCoordinatorR5RedirectDoesNotForwardServiceCredential
--- PASS: TestCoordinatorR5DisabledHealthcheckIsNotMissingApp
--- PASS: TestCoordinatorR5UnknownHealthIsNotReady
--- PASS: TestCoordinatorR5UseOfficialSubdomainName
--- PASS: TestCoordinatorR5MalformedListIsNotEmptySuccess
```

新增正式回归（不再依赖临时文件）：

| 用例 | 覆盖 |
| --- | --- |
| `TestRedirectDoesNotForwardServiceCredential` | 默认 client 不跟随 302、不泄露 token |
| `TestRedirectIsRefusedForInjectedClient` | 注入 client 同样拒绝，且调用方 client 未被修改 |
| `TestDisabledHealthcheckIsNotMissingApp` / `TestUnknownHealthIsNotReady` | health 语义 |
| `TestUseOfficialSubdomainName` | 权威 `subdomain_name` |
| `TestMalformedListIsNotEmptySuccess` / `TestIncompleteListObjectsAreRejected` / `TestInconsistentCountIsRejected` / `TestLegalEmptyListIsAllowed` | 响应完整性 |
| `TestOversizedResponseIsRefused` | 8 MiB 上限 |
| `TestConfigValidation` | 12 种非法配置 |
| `TestConnectionsForRunningOwnerWorkspace` | 终端 href 为 `/@owner/ws.agent/terminal`；子域无 agent |
| `TestMaliciousNamesCannotEscapeTheConfiguredHosts` | 恶意 agent 名 → `safe_target_unavailable` |
| `TestOutputMatchesFrozenSchema` | 键集/枚举/六 kind 唯一 |

## 7. W2 接线所需（构造与配置）

```go
coderaccess.New(coderaccess.Config{
    APIBaseURL:  u,   // LAB_POLICY_CODER_URL（内部，http(s)，无 userinfo/query/fragment）
    AccessURL:   a,   // LAB_POLICY_CODER_ACCESS_URL（https origin）
    AppHostname: h,   // LAB_POLICY_CODER_APP_HOSTNAME（*.apps...）
    Token:       s,   // 只读服务 token，仅后端
})
```

错误映射：`ErrInvalidRequest`→400；`coder.ErrNotFound`→404；`ErrUpstream`→503。
构造失败视为配置故障（503），不当作用户未登录。

## 8. 未执行 / 待联合验收

| 项 | 说明 |
| --- | --- |
| 真实 Coder API 往返 | 需候选环境；本轮仅 httptest |
| PTY 输入/缩放/断线重连 | 需真实集群与浏览器 |
| JupyterLab 保存 / 内核 WebSocket / 重启后 Home 保留 | 需真实工作区 |
| 浏览器 VS Code、桌面 VS Code 交接、SSH、owner 端口预览 | 需真实 Coder 与用户操作 |
| wildcard/DNS/TLS/代理回跳 | 需网关与证书 |
| 路径型应用 URL 最终核对 | 待现场 |

**HTTP 模拟返回的链接不等于 PTY/IDE 已连接**，报告与页面都不应这样表述。

## 9. 回滚

- 纯代码/文档修改，无迁移、无配置结构变化、无共享文件改动。
- 回滚 = `git revert` 本提交；若 W2 已接线，撤掉 provider 注入即回到“新接口 503、旧路径正常”。

## 10. 需要统筹/其他 worker

1. **W2**：用 §7 的 constructor 与配置接线；把 `ErrInvalidRequest`/`ErrUpstream` 映射成 400/503。
2. **统筹**：现场核对路径型应用 URL 与 wildcard/DNS/TLS。
3. **W4**：`handoff` 文案继续写“前往 Coder 连接”，不宣称一键连上桌面 VS Code。
