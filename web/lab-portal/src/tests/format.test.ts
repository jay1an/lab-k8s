import { describe, expect, it } from 'vitest'
import { formatBytes, formatCpu, formatCpuLimit, formatDateTime, formatDuration, formatLimit, NOT_CONFIGURED, UNKNOWN } from '../lib/format'

describe('formatting', () => {
  it('treats null usage as unavailable and null limits as not configured', () => {
    expect(formatBytes(null)).toBe(UNKNOWN)
    expect(formatBytes(undefined)).toBe(UNKNOWN)
    expect(formatLimit(null)).toBe(NOT_CONFIGURED)
    expect(formatCpuLimit(null)).toBe(NOT_CONFIGURED)
    expect(formatBytes(0)).toBe('0 B')
  })

  it('converts millicores and bytes without losing the distinction between 0 and null', () => {
    expect(formatCpu(8000)).toBe('8 vCPU')
    expect(formatCpu(500)).toBe('0.5 vCPU')
    expect(formatCpu(0)).toBe('0 vCPU')
    expect(formatBytes(1024 ** 3)).toBe('1 GiB')
    expect(formatBytes(10 * 1024 ** 3)).toBe('10 GiB')
  })

  it('formats durations for leases', () => {
    expect(formatDuration(90)).toBe('1.5 min')
    expect(formatDuration(3600)).toBe('1 h')
    expect(formatDuration(5400)).toBe('1.5 h')
    expect(formatDuration(2 * 86400)).toBe('2 d')
  })

  it('renders an unusable timestamp as unavailable', () => {
    expect(formatDateTime(null)).toBe(UNKNOWN)
    expect(formatDateTime('not-a-date')).toBe(UNKNOWN)
  })
})
