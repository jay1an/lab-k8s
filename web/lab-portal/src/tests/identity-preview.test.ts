// @vitest-environment node
import { chmodSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterAll, describe, expect, it } from 'vitest'
// @ts-expect-error integration 脚本为原生 ESM，无类型声明
import { classifyRoute, parseRequestTarget, readHandoffFile, validateHandoff } from '../../integration/identity-preview.mjs'

const now = Date.parse('2026-11-16T04:00:00Z')
const base = {
  schema_version: 'lab.identity-candidate.v1',
  candidate_id: 'candidate-test-0001',
  source_ref: '83050c8c74d7a30c39e8a4a3583cbff5a6e022fa',
  state: 'backends_ready',
  synthetic: true,
  expires_at: '2026-11-16T06:00:00Z',
  public_origin: 'http://127.0.0.1:4290',
  coder_api_origin: 'http://127.0.0.1:4301',
  policy_public_origin: 'http://127.0.0.1:4302',
  idp_issuer: 'http://127.0.0.1:4303/realms/lab-candidate',
}

const temp = mkdtempSync(join(tmpdir(), 'lab-identity-handoff-'))
afterAll(() => rmSync(temp, { recursive: true, force: true }))

describe('身份候选 handoff 校验', () => {
  it('接受严格回环、未过期的 synthetic handoff', () => {
    const parsed = validateHandoff(base, now)
    expect(parsed.candidate_id).toBe(base.candidate_id)
    expect(parsed.public_port).toBe(4290)
    expect(parsed.idp_issuer).toBe('http://127.0.0.1:4303/realms/lab-candidate')
  })

  it.each([
    ['schema', { schema_version: 'v2' }],
    ['state', { state: 'starting' }],
    ['synthetic', { synthetic: false }],
    ['expired', { expires_at: '2026-11-16T03:59:00Z' }],
    ['external', { coder_api_origin: 'http://192.0.2.10:4301' }],
    ['userinfo', { public_origin: 'http://user:pass@127.0.0.1:4290' }],
    ['path', { public_origin: 'http://127.0.0.1:4290/lab/' }],
    ['scheme', { policy_public_origin: 'https://127.0.0.1:4302' }],
    ['issuer path', { idp_issuer: 'http://127.0.0.1:4303/login' }],
    ['duplicate port', { policy_public_origin: 'http://127.0.0.1:4301' }],
    ['query', { public_origin: 'http://127.0.0.1:4290/?x=1' }],
  ])('拒绝 %s', (_name, patch) => {
    expect(() => validateHandoff({ ...base, ...patch }, now)).toThrow()
  })

  it('交接文件必须 0600、目录 0700', () => {
    const dir = join(temp, 'candidate')
    mkdirSync(dir, { mode: 0o700 })
    const file = join(dir, 'handoff.json')
    writeFileSync(file, JSON.stringify(base), { mode: 0o600 })
    chmodSync(dir, 0o700)
    expect(readHandoffFile(file, now).candidate_id).toBe(base.candidate_id)
    chmodSync(file, 0o644)
    expect(() => readHandoffFile(file, now)).toThrow(/0600/)
  })

  it('只接受 origin-form，拒绝 authority 覆盖与畸形输入', () => {
    expect(parseRequestTarget('/api/v2/lab/platform/me?x=1')).toEqual({ pathname: '/api/v2/lab/platform/me', search: '?x=1' })
    expect(parseRequestTarget('/lab/resources')).toEqual({ pathname: '/lab/resources', search: '' })
    for (const bad of [
      'http://127.0.0.1:9/steal',
      '//127.0.0.1:9/steal',
      '/\\127.0.0.1:9/steal',
      '/lab/#fragment',
      'lab/relative',
      '/lab/\u0000',
    ]) {
      expect(parseRequestTarget(bad), bad).toBeNull()
    }
  })

  it('拒绝空 userinfo（WHATWG 规范化前）', () => {
    expect(() => validateHandoff({ ...base, public_origin: 'http://@127.0.0.1:4290' }, now)).toThrow(/userinfo/)
  })

  it('最长前缀只在路径段边界命中 Policy', () => {
    expect(classifyRoute('/lab/')).toBe('portal')
    expect(classifyRoute('/healthz')).toBe('preview-health')
    expect(classifyRoute('/internal')).toBe('deny')
    expect(classifyRoute('/internal/secret')).toBe('deny')
    expect(classifyRoute('/api/v2/lab/platform')).toBe('policy')
    expect(classifyRoute('/api/v2/lab/platform/me')).toBe('policy')
    expect(classifyRoute('/api/v2/lab/platformx')).toBe('coder')
    expect(classifyRoute('/api/v2/users/me')).toBe('coder')
    expect(classifyRoute('/login')).toBe('coder')
  })
})
