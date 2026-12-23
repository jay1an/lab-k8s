> 历史文档，仅用于追溯早期实现。开发前请先读[当前说明](README.md)。

# 实验室门户（W4，第五轮）

Coder 试点之外的独立网页，提供中文的额度、申请审批、存储、集群资源与本人工作区入口。
工作区、网页终端、SSH、VS Code、JupyterLab 仍由官方 Coder 提供，门户只链接，不代理连接。

只消费两份冻结契约：

- `contracts/portal-public.v1.1.openapi.yaml`：原有身份、额度、申请、审批、存储接口（未改）。
- `contracts/portal-resources-access.v1.2.openapi.json`：本轮新增的三条只读接口
  `/resources/snapshot`、`/workspaces`、`/workspaces/{id}/connections`。

## 状态

- 全站中文（导航、正文、表单、状态、错误、弹窗、演示横幅、无障碍名称），协议字段与 GPU/软件专名保留。
- 新增“集群资源”：计算节点汇总、全部节点角色、逐卡型号/单卡显存/利用率/分配状态，来源独立降级，
  60 秒轮询并保留上次观测，缺失/过期显示“未知/数据过期/暂不可用”。
- 新增“我的工作区”：仅本人工作区，按服务端 `ready/handoff/instruction` 显示六种连接；
  恶意或不安全链接 fail closed；桌面 VS Code、端口预览走 Coder 交接；SSH 只复制命令。
- v1.1 的 LiveApi 9 项真实接口测试在 `coordination-round5-v1` 的 producer 上复跑通过。
- **v1.2 新接口尚未由 W2 实现**：该 ref 对 `/resources/snapshot`、`/workspaces` 返回 404；
  因此资源与工作区页面目前只有显式演示数据，真实联调待统筹合成 ref。
- 演示模式始终显示黄色横幅；live 失败绝不回退演示数据。

## 命令

需要 Node.js ≥ 22.12（已在 v22.20.0 / Linux amd64 验证）。

```bash
npm ci
npm run dev               # 开发服务器
npm run build             # 两份契约 + fixture + 类型 + 构建
npm test                  # 单元/组件测试（live 测试默认跳过）
npm run check             # 以上全部
npm run preview:demo      # 回环 4185，中文演示
npm run codegen           # 重新生成 v1.1 类型
npm run codegen:resources # 重新生成 v1.2 类型
npm run check:contract    # v1.1 哈希 + 再生成校验
npm run check:resources-contract   # v1.2 哈希 + 再生成校验
npm run check:fixtures             # v1.1 合成样例
npm run check:resources-fixtures   # v1.2 合成样例
npm run test:live         # 需要 LAB_PORTAL_LIVE_BASE 与会话 token
npm run capture:r5        # 通过 CDP 重拍截图
```

## 页面

| 路径 | 页面 |
| --- | --- |
| `/lab/` | 总览：身份、等级、额度、Home、资源池、有效授权 |
| `/lab/resources` | 集群资源：汇总、筛选、节点列表、逐卡展开 |
| `/lab/workspaces` | 我的工作区与六种连接方式 |
| `/lab/requests`、`/lab/requests/new`、`/lab/requests/:id` | 申请列表、提交、详情与撤回 |
| `/lab/grants` | 我的授权 |
| `/lab/storage` | Home、Scratch、公共数据与缓存的语义 |
| `/lab/admin/approvals`、`users`、`grants`、`audit` | 平台管理（仅 `is_admin`） |

## 演示模式

| 参数 | 作用 |
| --- | --- |
| `?mode=fixture` | 显式进入合成数据模式，并记住到本次会话结束 |
| `?persona=basic\|gpu\|advanced\|admin\|onboarding` | 演示角色 |
| `?scenario=fresh\|degraded\|unknown\|unsafe` | 资源/连接场景：正常、部分来源故障、分配未知、恶意链接 |

演示模式与角色在页面内导航和刷新后保持；`?mode=live` 会清除演示状态。
`scenario=unsafe` 只用于验证链接校验，会把 terminal 指向 `javascript:`、JupyterLab 指向外部域，
页面必须拒绝渲染为链接。

## 数据与安全约定

- `null` 限额显示“未配置”，`null` 用量显示“未知”，绝不补 0。
- “已分配”是全部工作负载的 requests（含系统负载），不是个人用量；余量不承诺可申请。
- 逐卡只显示型号/单卡显存/显存占用/利用率/分配状态；4 张 16 GB 卡不会显示成单卡 64 GB。
- 0% 利用率的已分配 GPU 仍显示“已分配”。
- 来源分别展示 `fresh/stale/unavailable/unknown` 与观测时间，汇总不会用健康节点冒充完整。
- 只打开 https 且属于官方 Coder 主机或 `*.apps.<coder 域>` 的链接；其他目标按不可用处理。
- 工作区/资源接口只读，不新增启动、停止或创建写接口；创建与启动仍走 Coder 原有流程。
- 不读取或保存 Coder 会话 Cookie 值；写请求只使用 `/me` 返回的 Lab CSRF token。

## 目录

```
src/i18n/zh.ts          统一中文文案与状态/错误映射
src/api/                v1.1/v1.2 生成类型、客户端、演示适配器与样例
src/pages/ResourcesPage.tsx、WorkspacesPage.tsx
src/lib/safeLink.ts     外部链接 fail-closed 校验
integration/            fake Coder、同源代理、live stack、CDP 截图脚本
screenshots/            中文截图与说明
```

## 已知限制

- 真实资源/工作区接口未实现（当前 ref 返回 404），页面仅演示数据可用；这是待统筹联调项，不是页面已通过。
- 未在真实 Coder/集群上验证终端、SSH、桌面 VS Code、JupyterLab 或端口预览；截图中的 URL 为 `.invalid` 样例。
- 轮询为 60 秒固定间隔；未实现可见性暂停以外的自适应策略。
- 无多语言切换，产品默认中文。

## 状态失效与受控链接（R5F）

- **新鲜度**：来源自称 `fresh` 不再足够。页面用本地时间与 `fresh_until` 判定；过期后
  当前值显示“未知/数据过期”，保留的只是历史观测时间。全局、节点、逐卡分别判断，
  后台回到前台也会重新评估。
- **会话/账号**：任一 API 返回 401 会清空身份并回到“会话已过期”页；401/403 会让列表
  清空旧数据；403 由页面显示无权限。账号切换会重置页面与连接缓存。
- **连接缓存**：工作区状态、Agent 状态、归属或观测时间变化后，已展开的连接立即失效并关闭；
  连接结果按客户端读取时间 60 秒过期，可“重新读取”。
- **分页**：工作区按 `next_cursor` 提供“加载更多”，追加时按 id 去重。
- **受控链接**：正式环境必须配置

  ```sh
  VITE_CODER_ACCESS_URL=https://coder.lab.internal[:端口]
  VITE_CODER_APP_HOSTNAME=*.apps.lab.internal
  ```

  主站端口严格匹配（配置 :8443 时不接受默认 443）；应用只接受 wildcard 的**子域**，
  裸 `apps` 域无效，应用端口只能是默认 443。未配置时所有外部入口关闭（fail closed）。演示配置（`.invalid` 域）只在
  `?mode=fixture` 或测试环境启用，不进入 live 默认。

### 新增演示场景

| `scenario` | 用途 |
| --- | --- |
| `expired` | 来源自称 fresh 但已过 `fresh_until`，验证过期与未知 |
| `expired-failing` | 过期后再刷新失败，验证横幅与不显示“最新” |
| `session` | 首次列表成功后刷新返回 401，验证会话失效清理 |
| `stopped` | 首次运行中、刷新后已停止，验证旧连接入口失效 |

## 环境与发布构建（R6）

- `VITE_PORTAL_ENV=production|review|demo` 决定页脚环境标签；`live` 只表示接口已连接。
- 正式构建默认关闭 fixture：`VITE_ALLOW_FIXTURE` 未设为 true 时，`?mode=fixture` 也被忽略，
  且演示适配器通过动态导入隔离；`npm run build` 末尾会检查产物不含演示数据/开发 token。
- 评审/演示需显式构建：

  ```sh
  npm run build:review   # 评审横幅 + 演示数据（4190/4189 这类环境）
  npm run build:demo     # 本机 4185 演示
  ```

- 正式候选静态包/容器/K8s 清单/同源路由表在
  [`deploy/lab-portal-candidate/`](../../deploy/lab-portal-candidate/README.md)；
  `npm run package:release` 生成 `target/lab-portal-release/manifest.json`（产物不入 Git）。
- 登录只跳官方 `/login?redirect=%2Flab%2F`，门户不收集密码、不签发会话、URL 不带 token。

## R7 回环身份候选（独立于 4190）

```sh
npm run build:identity          # VITE_PORTAL_ENV=identity，禁 fixture
node integration/identity-preview.mjs --handoff /abs/path/handoff.json --dist dist
# 默认使用 handoff.public_origin 端口（共同输入为 4290；本次 W2 交接为 4291）
```

- 只接受 W2 的 `lab.identity-candidate.v1` handoff：绝对路径、目录 0700/文件 0600、
  `backends_ready`、`synthetic=true`、未过期、四个回环 origin 端口互异；拒绝外部
  origin、userinfo、路径/query、https、4190。
- 路由：`/lab/` 静态；`/api/v2/lab/platform` 精确前缀 → Policy 公共 listener；其余
  `/api/v2/**`、`/login`、官方页面 → Coder；`/internal` 一律 404。查询串完整转发，
  Cookie/CSRF 原样透传，不注入服务 token，不根据请求参数选目标。
- 页面横幅明确“回环身份候选；资源、存储与连接尚未接入”；未登录显示中文“需要登录”，
  登录只跳官方 `/login?redirect=/lab/`，门户不收密码/不签会话。
- 边界实测：`node integration/identity-routing-check.mjs`（fake 后端只验证路由/失败关闭，
  不证明登录成功）；`node integration/identity-proxy-raw-check.mjs` 验证 absolute-form、
  `//authority`、反斜杠/畸形请求与 WebSocket upgrade 都不能改变上游，且 handoff 到期/
  删除/替换后停止转发。
- 代理只接受 origin-form path/query；上游 hostname/port 只来自已校验 handoff，
  Host/绝对 URL/参数都不能参与选目标。

真实浏览器联调必须使用 W2 `target/identity-candidate/<id>/handoff.json` 与私有
`browser-fixtures.json`；没有就绪/可用后端时不构造假登录，也不退回 fixture。

## R8 统一 OIDC 登录与退出

- 匿名页按钮“实验室账号登录”直接跳固定官方
  `/api/v2/users/oidc/callback?redirect=…`，不经过 Coder 的 Email/GitHub/OpenID Connect
  选择页；门户不收密码、不解析 code/state。
- 已登录侧栏提供“退出登录”：先带官方 CSRF 调用 `POST /api/v2/users/logout` 撤销当前
  Coder 浏览器会话，再跳本次 IdP 官方 end-session；成功后回到 `/lab/signed-out`，
  显示“已退出登录”和主动重新登录入口。
- 退出配置来自预览从 handoff 生成的 `/lab/identity-config.json`（或正式构建的
  `VITE_IDP_*` 公开值）；只含 issuer/client_id/end_session/固定回跳，不含 secret/token。
  handoff 可选字段：`idp_client_id`、`idp_end_session_endpoint`、
  `post_logout_redirect_uri`（必须精确为 `<public_origin>/lab/signed-out`）。
- 失败时隐藏旧敏感视图并区分 Coder/IdP/配置步骤，提供重试；Coder 500、IdP 不可达有
  真实浏览器故障注入脚本：
  `node integration/identity-logout-failure-check.cjs`。
- 同浏览器其他标签页通过 BroadcastChannel/localStorage 同步失效；不清 localStorage
  代替服务端注销。

## R8F 退出状态与配置边界

- `/lab/signed-out` 不再静态宣称成功：有效会话显示“当前仍处于登录状态”；无会话且没有
  本次 IdP 回跳 state 时显示“当前未登录/未检测到退出确认”；只有 IdP end-session 带回
  与 sessionStorage 匹配的 state 且 `/me` 已 401 才显示“已退出登录”。
- 退出状态由 Provider 持有，AppShell 卸载后仍保留；Coder logout 成功后立即清身份/CSRF/
  缓存并通知其他标签，之后配置/IdP 失败不会回填旧视图。getMe 使用代际号，晚到响应不能
  重建旧身份；BroadcastChannel 在 Provider 卸载时关闭。
- 退出配置校验要求可信 issuer 锚点（`VITE_IDP_TRUSTED_ISSUER`）或本机 HTTP 身份候选；
  未知 HTTPS issuer 即使 endpoint 配套也拒绝；原始空 userinfo 拒绝；已存在但非法的
  `/lab/identity-config.json` 失败关闭，只有端点 404 且显式 `VITE_IDP_STATIC_CONFIG=true`
  才加载静态构建值。
- `integration/identity-logout-failure-check.cjs` 先校验 handoff/fixtures 的 0700/0600、
  schema/有效期/candidate_id/origin，并复用 browser helper 的精确 IdP 校验后再注入
  Coder 500 / IdP 不可达故障。

## R8J 退出页未知状态

`signed-out` 只有在当前 `/me` 明确 401 时才可显示完成/匿名；503、断网或其他未知错误
显示“无法确认当前登录状态”与重试，不被旧 complete 标记或回跳 state 覆盖。有效会话
仍显示“当前仍处于登录状态”。组件正负对照见 `src/tests/signed-out.test.tsx`。
