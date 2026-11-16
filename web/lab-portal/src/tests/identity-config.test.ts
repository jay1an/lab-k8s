import { describe, expect, it } from 'vitest'
import { validateIdentityConfig } from '../lib/identityConfig'

const origin = window.location.origin

function config(overrides: Record<string, unknown> = {}) {
  return {
    schema_version: 'lab.identity-runtime.v1',
    issuer: 'http://127.0.0.1:32961/realms/lab-candidate',
    client_id: 'coder',
    end_session_endpoint: 'http://127.0.0.1:32961/realms/lab-candidate/protocol/openid-connect/logout',
    post_logout_redirect_uri: `${origin}/lab/signed-out`,
    ...overrides,
  }
}

describe('退出公开配置校验', () => {
  it('接受本次 issuer/client/精确回跳', () => {
    expect(validateIdentityConfig(config()).client_id).toBe('coder')
  })

  it.each([
    ['version', { schema_version: 'v2' }],
    ['external issuer', { issuer: 'https://evil.example/realms/x' }],
    ['unknown https with matching endpoint', { issuer: 'https://other.lab.invalid/realms/other', end_session_endpoint: 'https://other.lab.invalid/realms/other/protocol/openid-connect/logout' }],
    ['userinfo', { post_logout_redirect_uri: `${origin.replace('//', '//user:pass@')}/lab/signed-out` }],
    ['wrong post path', { post_logout_redirect_uri: `${origin}/lab/` }],
    ['wrong end path', { end_session_endpoint: 'http://127.0.0.1:32961/realms/lab-candidate/protocol/openid-connect/auth' }],
    ['end origin mismatch', { end_session_endpoint: 'http://127.0.0.1:1/realms/lab-candidate/protocol/openid-connect/logout' }],
  ])('拒绝 %s', (_name, patch) => {
    expect(() => validateIdentityConfig(config(patch))).toThrow()
  })
})
