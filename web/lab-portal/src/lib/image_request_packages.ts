export interface ImagePackageInput {
  name: string
  version?: string
}

export interface ParsedImagePackages {
  packages: ImagePackageInput[]
  error: string | null
}

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*$/
const VERSION_RE = /^[0-9][A-Za-z0-9.!+_-]*$/

function invalidSegment(raw: string, index: number, detail: string): ParsedImagePackages {
  const shown = raw.length > 48 ? `${raw.slice(0, 45)}…` : raw
  return { packages: [], error: `第 ${index + 1} 项“${shown}”${detail}` }
}

export function parseImagePackages(input: string): ParsedImagePackages {
  if (!input.trim()) return { packages: [], error: null }
  const packages: ImagePackageInput[] = []
  const segments = input.split(/[\n,]/).map((part) => part.trim()).filter(Boolean)
  for (let index = 0; index < segments.length; index += 1) {
    const raw = segments[index]
    const tokens = raw.replace(/\s*==\s*/g, '==').split(/\s+/).filter(Boolean)
    for (let cursor = 0; cursor < tokens.length; cursor += 1) {
      const token = tokens[cursor]
      if (token.includes('==')) {
        const parts = token.split('==')
        if (parts.length !== 2 || !NAME_RE.test(parts[0]) || !VERSION_RE.test(parts[1])) {
          return invalidSegment(raw, index, '的包名或版本不合法；请写成 name==version。')
        }
        packages.push({ name: parts[0], version: parts[1] })
        continue
      }
      if (/[<>!~;*@[\]()=/\\]/.test(token)) {
        return invalidSegment(raw, index, '含有不支持的版本约束；请使用 == 或空格写法。')
      }
      if (!NAME_RE.test(token)) {
        return invalidSegment(raw, index, '的包名不合法。')
      }
      const next = tokens[cursor + 1]
      if (next && VERSION_RE.test(next)) {
        packages.push({ name: token, version: next })
        cursor += 1
      } else {
        packages.push({ name: token })
      }
    }
  }
  if (packages.length > 100) {
    return { packages: [], error: '一次最多提交 100 个软件包。' }
  }
  return { packages, error: null }
}
