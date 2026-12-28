import { afterEach, describe, expect, it, vi } from 'vitest'
import { safeCoderHref } from '../lib/safeLink'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import type { LinkPolicy } from '../lib/linkPolicy'

const plain: LinkPolicy = { accessUrl: 'https://coder.lab.internal', appHostname: '*.apps.lab.internal' }

describe('受控链接校验', () => {
  afterEach(() => { vi.unstubAllEnvs() })

  it('单元测试使用与示例工作区一致的地址', () => {
    expect(resolveLinkPolicy('live')).toEqual(resolveLinkPolicy('fixture'))
  })

  it('缺少或写错部署地址时不回退到演示地址', () => {
    vi.stubEnv('VITE_CODER_ACCESS_URL', undefined)
    expect(resolveLinkPolicy('live')).toBeNull()
    vi.stubEnv('VITE_CODER_ACCESS_URL', plain.accessUrl)
    vi.stubEnv('VITE_CODER_APP_HOSTNAME', 'apps.lab.internal')
    expect(resolveLinkPolicy('live')).toBeNull()
    vi.stubEnv('VITE_CODER_APP_HOSTNAME', plain.appHostname)
    expect(resolveLinkPolicy('live')).toEqual(plain)
    expect(resolveLinkPolicy('fixture')).not.toEqual(plain)
  })

  it('主站：默认端口只接受 443/空', () => {
    expect(safeCoderHref('https://coder.lab.internal/@demo/ws', plain)).not.toBeNull()
    expect(safeCoderHref('https://coder.lab.internal:443/@demo/ws', plain)).not.toBeNull()
    expect(safeCoderHref('https://coder.lab.internal:8443/@demo/ws', plain)).toBeNull()
  })

  it('主站显式配置 :8443 时只接受该 origin，不回退默认 443', () => {
    const withPort: LinkPolicy = { accessUrl: 'https://coder.lab.internal:8443', appHostname: '*.apps.lab.internal' }
    expect(safeCoderHref('https://coder.lab.internal:8443/@demo/ws', withPort)).not.toBeNull()
    expect(safeCoderHref('https://coder.lab.internal/@demo/ws', withPort)).toBeNull()
    expect(safeCoderHref('https://coder.lab.internal:9443/x', withPort)).toBeNull()
  })

  it('应用：只接受 wildcard 子域，裸域和未配置端口被拒绝', () => {
    expect(safeCoderHref('https://jupyter--main--x--demo.apps.lab.internal/', plain)).not.toBeNull()
    expect(safeCoderHref('https://a.apps.lab.internal:443/', plain)).not.toBeNull()
    expect(safeCoderHref('https://apps.lab.internal/', plain)).toBeNull()
    expect(safeCoderHref('https://a.apps.lab.internal:8443/', plain)).toBeNull()
    expect(safeCoderHref('https://x.coder.lab.internal/x', plain)).toBeNull()
  })

  it('裸 apps 域配置本身不被当作 wildcard', () => {
    const malformed: LinkPolicy = { accessUrl: 'https://coder.lab.internal', appHostname: 'apps.lab.internal' }
    expect(safeCoderHref('https://a.apps.lab.internal/', malformed)).toBeNull()
    expect(safeCoderHref('https://coder.lab.internal/x', malformed)).not.toBeNull()
  })

  it('拒绝伪造前缀、外部域、凭据与恶意协议', () => {
    for (const bad of [
      'javascript:alert(1)',
      'data:text/html,x',
      'file:///etc/passwd',
      'http://coder.lab.internal/x',
      'https://evil.example/x',
      'https://coder.lab.internal.evil.example/x',
      'https://user:pass@coder.lab.internal/x',
      'https://evil.apps.lab.internal.example/x',
      '',
      null,
    ]) {
      expect(safeCoderHref(bad, plain), String(bad)).toBeNull()
    }
  })

  it('只有显式演示模式才使用 .invalid 信任根', () => {
    expect(resolveLinkPolicy('fixture')?.accessUrl).toBe('https://coder.example.invalid')
    expect(resolveLinkPolicy('fixture')?.appHostname).toBe('*.apps.example.invalid')
  })
})
