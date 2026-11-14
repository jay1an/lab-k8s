import { describe, expect, it } from 'vitest'
import { safeCoderHref } from '../lib/safeLink'
import type { LinkPolicy } from '../lib/linkPolicy'

const policy: LinkPolicy = { accessUrl: 'https://coder.lab.internal', appHostname: '*.apps.lab.internal' }

describe('受控链接校验', () => {
  it('接受配置的主站与 app wildcard 子域', () => {
    expect(safeCoderHref('https://coder.lab.internal/@demo/demo-training', policy)).toBe(
      'https://coder.lab.internal/@demo/demo-training',
    )
    expect(safeCoderHref('https://jupyter--main--x--demo.apps.lab.internal/', policy)).not.toBeNull()
    expect(safeCoderHref('https://apps.lab.internal/', policy)).not.toBeNull()
  })

  it('接受主站显式配置的非标准端口，拒绝未配置端口', () => {
    const withPort: LinkPolicy = { accessUrl: 'https://coder.lab.internal:8443', appHostname: '*.apps.lab.internal' }
    expect(safeCoderHref('https://coder.lab.internal:8443/x', withPort)).not.toBeNull()
    expect(safeCoderHref('https://coder.lab.internal:9443/x', withPort)).toBeNull()
    expect(safeCoderHref('https://coder.lab.internal:8443/x', policy)).toBeNull()
  })

  it('拒绝外部域、伪造前缀、应用挂错域、凭据与恶意协议', () => {
    for (const bad of [
      'javascript:alert(1)',
      'data:text/html,x',
      'file:///etc/passwd',
      'http://coder.lab.internal/x',
      'https://evil.example/x',
      'https://coder.lab.internal.evil.example/x',
      'https://x.coder.lab.internal/x',
      'https://app.coder.lab.internal/x',
      'https://user:pass@coder.lab.internal/x',
      'https://evil.apps.lab.internal.example/x',
      '',
      null,
    ]) {
      expect(safeCoderHref(bad, policy), String(bad)).toBeNull()
    }
  })

  it('没有受控配置时一律拒绝', () => {
    expect(safeCoderHref('https://coder.lab.internal/x', null)).toBeNull()
  })
})
