// Coder accepts up to three decimal places. Its pod requests GiB as a
// Kubernetes quantity, so a fractional byte counts as one whole byte.
export const GiB = 2 ** 30
export const millicoresPerCpu = 1000
const decimal = /^(?:[1-9]\d{0,5}(?:\.\d{1,3})?|0\.\d{1,3})$/

export function validSize(text: string) {
  return decimal.test(text) && Number(text) > 0
}

function memoryBytes(value: number) {
  return Math.ceil(value * GiB)
}

export function workspaceUnits(cpu: string, memory: string) {
  return {
    cpu_millicores: Math.round(Number(cpu) * millicoresPerCpu),
    memory_bytes: memoryBytes(Number(memory)),
  }
}

// A budget may also contain an exact number of MiB or bytes from an older
// disk. Preserve those values. Never silently round a fractional card,
// workspace count or millicore to an integer.
export function quotaUnits(text: string, scale: number) {
  if (!text) return 0
  if (text.length > 64 || !/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(text)) return NaN
  const [whole, decimal = ''] = text.split('.')
  const fraction = decimal.replace(/0+$/, '')
  if (scale === GiB && fraction.length <= 3) return memoryBytes(Number(text))
  const numerator = BigInt(whole + fraction || '0') * BigInt(scale)
  const divisor = 10n ** BigInt(fraction.length)
  return numerator % divisor === 0n ? Number(numerator / divisor) : NaN
}

// Recover the original form value only if submitting it would give the same
// byte count. Otherwise use the full precision of the stored budget.
export function quotaGiB(bytes: number) {
  const value = bytes / GiB
  const threeDigits = Math.round(value * 1000) / 1000
  return memoryBytes(threeDigits) === bytes ? threeDigits : value
}
