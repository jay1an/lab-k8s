import { describe, expect, it } from 'vitest'
import { coderLoginHref } from '../lib/session'

describe('官方登录交接', () => {
  it('使用固定官方 /login?redirect= 形式，不携带 token', () => {
    expect(coderLoginHref('/lab/resources?tab=gpu')).toBe('/login?redirect=%2Flab%2Fresources%3Ftab%3Dgpu')
    expect(coderLoginHref('/lab/')).toBe('/login?redirect=%2Flab%2F')
    expect(coderLoginHref('/evil.example')).toBe('/login?redirect=%2Flab%2F')
    expect(coderLoginHref('/lab/')).not.toMatch(/token|cookie|session=/i)
  })
})
