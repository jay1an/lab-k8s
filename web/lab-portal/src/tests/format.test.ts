import { describe, expect, it } from 'vitest'
import { formatBytes, formatCpu, formatCpuLimit, formatDateTime, formatDuration, formatLimit, NOT_CONFIGURED, UNKNOWN } from '../lib/format'

describe('格式化', () => {
  it('null 用量显示未知，null 上限显示未配置，绝不显示成 0', () => {
    expect(formatBytes(null)).toBe(UNKNOWN)
    expect(formatBytes(undefined)).toBe(UNKNOWN)
    expect(formatLimit(null)).toBe(NOT_CONFIGURED)
    expect(formatCpuLimit(null)).toBe(NOT_CONFIGURED)
    expect(formatBytes(0)).toBe('0 B')
  })

  it('换算 vCPU 与容量，且保留 0 与 null 的区别', () => {
    expect(formatCpu(8000)).toBe('8 vCPU')
    expect(formatCpu(500)).toBe('0.5 vCPU')
    expect(formatCpu(0)).toBe('0 vCPU')
    expect(formatBytes(1024 ** 3)).toBe('1 GiB')
    expect(formatBytes(10 * 1024 ** 3)).toBe('10 GiB')
  })

  it('租期使用中文单位', () => {
    expect(formatDuration(90)).toBe('1.5 分钟')
    expect(formatDuration(125 * 60)).toBe('2 小时 5 分钟')
    expect(formatDuration(3600)).toBe('1 小时')
    expect(formatDuration(2 * 86400)).toBe('2 天')
  })

  it('时间按新加坡时区显示，非法时间为未知', () => {
    expect(formatDateTime('2026-11-14T00:00:00Z')).toBe('2026/11/14 08:00')
    expect(formatDateTime(null)).toBe(UNKNOWN)
    expect(formatDateTime('not-a-date')).toBe(UNKNOWN)
  })
})
