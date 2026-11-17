#!/usr/bin/env node
// 生产构建必需公开退出配置：缺可信 issuer 锚点直接失败；review/demo 不受影响。
const env = process.env
if ((env.VITE_PORTAL_ENV ?? "production") !== "production") process.exit(0)

function fail(message) {
  console.error(`check-production-config: ${message}`)
  process.exit(1)
}
function url(value, label, { permitPath = false } = {}) {
  let parsed
  try { parsed = new URL(value ?? "") } catch { fail(`${label} 缺失或非法`) }
  if (parsed.protocol !== "https:" && env.VITE_ALLOW_HTTP_IDP !== "true") fail(`${label} 必须是 https`)
  if (parsed.username || parsed.password || parsed.search || parsed.hash) fail(`${label} 不能含凭据/query/fragment`)
  if (!permitPath && parsed.pathname !== "/" && parsed.pathname !== "") fail(`${label} 不能带路径`)
  return parsed
}

const trusted = url(env.VITE_IDP_TRUSTED_ISSUER, "VITE_IDP_TRUSTED_ISSUER", { permitPath: true })
if (!/^\/realms\/[A-Za-z0-9._-]+$/.test(trusted.pathname)) fail("VITE_IDP_TRUSTED_ISSUER 必须指向 /realms/<realm>")

const staticMode = env.VITE_IDP_STATIC_CONFIG === "true"
const runtimeMode = env.VITE_IDP_RUNTIME_CONFIG === "true"
if (!staticMode && !runtimeMode) fail("生产构建必须提供 VITE_IDP_STATIC_CONFIG=true 或 VITE_IDP_RUNTIME_CONFIG=true（并提供可信 issuer）")

if (staticMode) {
  const issuer = url(env.VITE_IDP_ISSUER, "VITE_IDP_ISSUER", { permitPath: true })
  const end = url(env.VITE_IDP_END_SESSION_ENDPOINT, "VITE_IDP_END_SESSION_ENDPOINT", { permitPath: true })
  const post = url(env.VITE_IDP_POST_LOGOUT_REDIRECT, "VITE_IDP_POST_LOGOUT_REDIRECT", { permitPath: true })
  if (issuer.origin !== trusted.origin || issuer.pathname !== trusted.pathname) fail("VITE_IDP_ISSUER 与可信锚点不一致")
  if (!env.VITE_IDP_CLIENT_ID || !/^[A-Za-z0-9._-]{1,128}$/.test(env.VITE_IDP_CLIENT_ID)) fail("VITE_IDP_CLIENT_ID 缺失或非法")
  if (end.origin !== issuer.origin || end.pathname !== `${issuer.pathname}/protocol/openid-connect/logout`) fail("VITE_IDP_END_SESSION_ENDPOINT 不属于本次 issuer")
  if (post.pathname !== "/lab/signed-out") fail("VITE_IDP_POST_LOGOUT_REDIRECT 必须是 /lab/signed-out")
}
console.log("check-production-config: OK")
