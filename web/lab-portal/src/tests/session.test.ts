import { describe, expect, it } from 'vitest'
import { coderLoginHref } from '../lib/session'

describe('统一 OIDC 登录交接', () => {
  it('直接使用固定官方 OIDC callback + redirect，不先进入多选登录页', () => {
    expect(coderLoginHref('/lab/resources?tab=gpu')).toBe(
      '/api/v2/users/oidc/callback?redirect=%2Flab%2Fresources%3Ftab%3Dgpu',
    )
    expect(coderLoginHref('/lab/')).toBe('/api/v2/users/oidc/callback?redirect=%2Flab%2F')
    expect(coderLoginHref('/evil.example')).toBe('/api/v2/users/oidc/callback?redirect=%2Flab%2F')
    expect(coderLoginHref('/lab/')).not.toMatch(/token|cookie|session=/i)
  })
})
