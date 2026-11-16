# W4 R8F：退出完成判据、状态保持与配置信任边界

日期：2026-11-16（新加坡）。沿用原工作树/分支 `worker/w4-round6-joint`。
前端源码 **`ae71ec1c2c88bb6679d868c8df765edcb9197e7a`**；本报告随后提交。

## 1. 当前结论

- 已修复 `/lab/signed-out` 无条件显示“已退出登录”：现在依据实际 `/me`、本次 IdP
  end-session 回跳 `state` 与 sessionStorage 标记显示。
- 已把退出流程移入 Provider：Coder logout 确认后**立即**清身份/CSRF/缓存并通知其他标签；
  后续配置/IdP 失败仍保留分阶段错误页。getMe 使用代际号，晚到响应不能重建旧身份。
- 配置校验改为可信锚点：未知 HTTPS issuer 即使配套 endpoint 也拒绝；空 userinfo 拒绝；
  已存在但非法的 runtime 配置失败关闭，只有端点 404 + 显式静态模式才回退构建值。
- **完整 IdP 退出仍被 W2 阻塞**：当前候选 Keycloak client 未登记
  `post_logout_redirect_uri`，end-session 显示“无效的跳转链接”。因此本次仍不能声称
  “完成退出→回退 signed-out→重新登录必须输密码”。
- 直接 OIDC 登录、Coder 会话注销、跨标签失效、失败/取消/未确认状态均已实测；没有把
  Coder 401 或静态页面当成完整退出。

## 2. 真实 ref / candidate

| 项 | 值 |
| --- | --- |
| 前端 source_ref | `ae71ec1c2c88bb6679d868c8df765edcb9197e7a` |
| W2 后端 source_ref | `85525138ca6ec3f91be933f2ce5e2704cf4ff831` |
| candidate_id | `cand-2ab85f2588` |
| public origin | `http://127.0.0.1:4302` |
| IdP issuer | `http://127.0.0.1:32961/realms/lab-candidate` |
| 有效期 | 2026-11-16 18:18:31 SGT（UTC 10:18:31） |
| 当前预览 PID | **2921684**（原始 W2 handoff，无退出字段） |

W2 原 handoff：
`/home/jay1an/coder/worktrees/w2-round6-auth-evidence/target/identity-candidate/cand-2ab85f2588/handoff.json`

## 3. 页面状态修正

`SignedOutPage` 现在：

- 若 `/me` 仍为 200：显示“当前仍处于登录状态”，不显示“已退出登录”；
- 若本次 IdP 回跳携带的 `state` 与 sessionStorage 中本次退出的 state 匹配，且 `/me` 已 401：
  显示“已退出登录”，标记完成；
- 直接手输/刷新没有完成标记：显示“当前未登录/未检测到退出确认”，不冒充完整成功；
- 刷新后完成标记保持；不自动 SSO，只给主动“实验室账号登录”；
- 取消/失败不会产生匹配 state，因此不会显示完成。

实测：

- 有效会话直接访问 `/lab/signed-out` → “当前仍处于登录状态”，两 `/me` 200；
- 匿名无标记访问 → “当前未登录”，不出现“已退出登录”；
- Coder logout 成功后两 `/me` 401；
- 配置缺失（原 handoff 无退出字段）→ 分阶段错误页持续存在，第二标签失效，旧敏感视图隐藏。

## 4. 本地失效/竞态/配置

- Coder logout 200 或 401 后立即 `logoutLocal()`：清 me/CSRF/预览缓存、BroadcastChannel +
  storage 通知；即使随后配置/IdP 失败也不回填。
- 退出状态保存在 Provider，AppShell 卸载不丢；错误页由 AppRoutes 依据 Provider 状态渲染。
- `generationRef` 递增作废旧 getMe；getMe 仅在代际未变时写 me/loading/error；BroadcastChannel
  在 Provider 卸载时关闭。
- `identityConfig`：
  - 有 `VITE_IDP_TRUSTED_ISSUER` 时要求 issuer 精确匹配锚点；
  - 无锚点时只接受本机 HTTP 身份候选，未知 HTTPS 一律拒绝；
  - 原始 `http://@…` userinfo 在任何 URL 字段都拒绝；
  - runtime 端点存在但非法/非 JSON 直接失败，不回退 `VITE_IDP_*`；
  - 仅 404 且 `VITE_IDP_STATIC_CONFIG=true` 才加载声明静态配置，且必须带可信 issuer。

## 5. 检查与证据

| 检查 | 结果 |
| --- | --- |
| 类型检查 | 0 |
| 测试 | **68 passed / 17 skipped** |
| 中央 `r8-logout-config-probes.cjs` | **5/5**（`target/review-round8/logout-config-WgEunt/review.json`） |
| Coder 500 / IdP 不可达故障浏览器 | **4/4** |
| 有效会话 signed-out 反例 | 通过（不宣称退出） |
| 匿名 signed-out | 通过（显示未确认，不宣称完成） |
| Coder logout 后 Coder/Lab 401 | 通过 |
| 配置缺失错误持久 + 第二标签失效 | 通过 |
| IdP end-session 回跳 | **阻塞**：Keycloak 无效跳转链接 |
| 退出后重新登录需密码 | 未执行（依赖上项） |

截图（忽略 target，不含密码/code/state）：

```
target/review-round8/browser-out/22-identity-entry.png
target/review-round8/browser-out/23-identity-idp-login.png
target/review-round8/browser-out/24-identity-success.png
target/review-round8/browser-out/25-identity-admin.png
target/review-round8/browser-out/27-identity-logout-redirect-blocked.png
target/review-round8/failure-out/logout-coder-500.png
target/review-round8/failure-out/logout-idp-unreachable.png
target/review-round8/failure-out/logout-config-missing.png
target/review-round8/signed-out-page.png
target/review-round8/cross-tab-after-logout.png
```

## 6. 等待 W2

W2 需在新 realm/client 登记精确
`post_logout_redirect_uri=http://<public_origin>/lab/signed-out`（生产 HTTPS），并在新
handoff 提供非敏感：

```
idp_client_id
idp_end_session_endpoint
post_logout_redirect_uri
```

之后用新活 handoff 重跑
`integration/identity-browser-check.cjs` 才能验证：IdP 中文确认 → 精确回跳 →
“已退出登录” → 重新登录出现密码页 → 同 UUID；管理员同流程；另一隔离浏览器不受影响。
当前用自行补字段的旧 handoff 只作为 UI 诊断，**不作为通过证据**。

## 7. 运行/停止与未执行

```sh
node integration/identity-preview.mjs \
  --handoff /home/jay1an/coder/worktrees/w2-round6-auth-evidence/target/identity-candidate/cand-2ab85f2588/handoff.json \
  --dist dist
kill 2921684
```

未执行：完整 IdP 退出回跳、退出后密码再登录、管理员退出完成、真实资源/存储/连接、
终端/IDE/SSH、集群/网关/TLS。4190 已退役未重启；4302 候选保持至原 TTL；未触碰 W2 文件、
现有 Keycloak 或真实账号库。
