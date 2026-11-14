import { describe, expect, it } from 'vitest'
import { safeCoderHref } from '../lib/safeLink'

const coder = 'https://coder.example.invalid/@demo-member/demo-training'

describe('安全链接校验', () => {
  it('接受官方 Coder 主机与应用子域', () => {
    expect(safeCoderHref('https://coder.example.invalid/@demo-member/demo-training.main/terminal', coder)).toBe(
      'https://coder.example.invalid/@demo-member/demo-training.main/terminal',
    )
    expect(
      safeCoderHref('https://jupyterlab--main--demo-training--demo-member.apps.example.invalid/', coder),
    ).not.toBeNull()
  })

  it('拒绝脚本、data、http、外部域、凭据和非标准端口', () => {
    for (const bad of [
      'javascript:alert(document.cookie)',
      'data:text/html,<script>alert(1)</script>',
      'http://coder.example.invalid/workspace',
      'https://evil.example.invalid/collect',
      'https://user:pass@coder.example.invalid/x',
      'https://coder.example.invalid:8443/x',
      'file:///etc/passwd',
      '',
      null,
    ]) {
      expect(safeCoderHref(bad, coder), String(bad)).toBeNull()
    }
  })

  it('没有基准地址时不放行', () => {
    expect(safeCoderHref('https://coder.example.invalid/x', null)).toBeNull()
    expect(safeCoderHref('https://coder.example.invalid/x', 'not-a-url')).toBeNull()
  })
})
