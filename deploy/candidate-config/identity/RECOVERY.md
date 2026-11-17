# 身份退出/登录恢复（候选）

## 配置缺失或版本不支持

门户不得显示“已退出登录”。页面应显示配置错误并允许重试。
检查 `/lab/identity-config.json` 是否为五字段且带
`schema_version=lab.identity-runtime.v1`；修正后用同一构建的
`VITE_IDP_TRUSTED_ISSUER` 重新构建，不能只手工替换下载 JSON。

## Coder 已退出但 IdP 退出失败

- 只完成 Coder 注销时，不要显示“已退出登录”；显示“无法确认身份服务已退出”并允许重试/重新发起。
- 用户从 `https://coder-candidate.lab.internal/lab/` 重新进入，不要复用旧回调 URL。
- 如果 Keycloak SSO 仍存在，重新登录可能直接回到同一账号；要切换账号，先在当前
  IdP 退出（或使用隔离浏览器），再从门户 `/lab/` 发起全新登录。
- 成功退出后再次登录应要求账号/密码；若未要求，先确认 IdP end-session 回跳与
  `post_logout_redirect_uri` 精确为 `/lab/signed-out`，不要关闭 state/nonce/Cookie 校验。

## 一次性 callback / state

- 新单标签页登录：从 `/lab/` 发起，只使用本次生成的 state/nonce。
- 刷新旧 callback、从另一标签页覆盖流程、或使用历史 URL：必须被拒绝（state/nonce/
  Cookie 不匹配），不得自动登录。
- 恢复：关闭错误页，回到门户 `/lab/` 重新发起；不要手工拼接/复用 code、state 或
  callback 查询参数，也不要记录到报告。

## 本配置的公开值

issuer `https://idp-candidate.lab.internal/realms/lab-candidate`、client `coder`、
end-session `.../protocol/openid-connect/logout`、
回跳 `https://coder-candidate.lab.internal/lab/signed-out`；不含 secret/token。
