# 同源路由输入（W4 给 W3 的接缝）

门户只提供静态文件，不代理 API、不终止 TLS、不修改网关。下表是候选入口需要的**最长前缀**
与目标服务；具体 Ingress/Gateway、TLS、DNS 由 W3 依现有环境确认后接线，本仓库不 apply。

| 路径 | 目标 | 端口 | 说明 |
| --- | --- | --- | --- |
| `/`、`/login` | 官方 Coder（coderd） | 内部 `http://coder.lab-coder-official.svc.cluster.local:3000` | 官方登录页；门户不接收密码 |
| `/lab`、`/lab/` | `lab-portal-candidate.lab-portal-candidate.svc` | 8080 | 静态门户；SPA 回退到 `/lab/index.html` |
| `/lab/assets/*` | 同上 | 8080 | 长缓存，文件名含 hash |
| `/api/v2/lab/platform/**` | `lab-policy-public.lab-policy.svc.cluster.local` 公共监听 | 8099 | **最长前缀**，必须先于 Coder 的 `/api/v2/` 匹配 |
| `/api/v2/lab/platform`（无尾斜杠） | 同上 | 8099 | 精确匹配 |
| `/api/v2/**` | 官方 Coder（coderd） | 3000 | 工作区、模板、构建、应用、Agent 等官方 API |
| `/api/v1/**` | 官方 Coder | 3000 | 兼容路径 |
| `/ws`、PTY/终端/应用 WebSocket 路径 | 官方 Coder | 3000 | 需要 Upgrade 透传；门户不参与 |
| `*.<app wildcard>`（例：`*.apps.coder-candidate.lab.internal`） | 官方 Coder 应用代理 | 3000 | 门户只生成受控链接，不代理 |
| `/internal/**` | **拒绝** | — | Policy 内部 `lab-policy-internal.lab-policy.svc.cluster.local:8100` 不进入外部路由 |
| `/healthz` | 仅集群内 Probe | 8080 | 门户健康检查；不对外暴露 |
| Resources（内部） | `lab-resources.lab-resources.svc.cluster.local` | 18710 | 仅 Policy 读取，不对外 |

## 登录与 Cookie

- 官方 Cookie 名：`coder_session_token`（HttpOnly，由 Coder 设置）。门户 JS 不读取、不写入、不保存。
- 未登录/会话过期：门户显示“会话已过期”，链接到 `/login?redirect=%2Flab%2F`。该参数来自固定官方
  前端 `site/src/utils/redirect.ts` 的 `embedRedirect`/`retrieveRedirect`，不自行拼接。
- 门户静态服务对 `/` 返回 404，不重定向到 `/lab/`，因此不会与 Coder 的 `/` 形成循环。
- CSRF：`GET /api/v2/lab/platform/me` 返回 Lab 专用 token，写请求带 `X-Lab-CSRF`。
- 禁止在 URL、localStorage 或页面中放置会话 token；开发代理的 `?token=` 只存在于本机
  `integration/` 工具，不进入候选镜像。

## 环境标识

- `VITE_PORTAL_ENV=production|review|demo` 决定页脚环境标签；`live` 只表示“接口已连接”。
- 正式候选：`VITE_ALLOW_FIXTURE=false`，即使 `?mode=fixture` 也走真实接口，不生成假账号。
- 评审/演示构建必须显式设置 `VITE_ALLOW_FIXTURE=true` 与 `VITE_PORTAL_ENV=review|demo`，
  并展示评审横幅；4190 评审不受本候选影响。
