import { normalizeName } from './environmentComponents'

// A small common subset for the workspace terminal and training runner.
// Do not interpret shell commands, URLs, index options, extras or local paths.
const distribution = /^([a-z\d](?:[a-z\d._-]*[a-z\d])?)(.*)$/i
const specifier = /^(===|==|!=|~=|<=?|>=?)\s*((?:\d+!)?\d+(?:\.\d+)*(?:\.\*|(?:a|b|rc|\.post|\.dev)\d+)?(?:\+[a-z\d]+(?:[._-][a-z\d]+)*)?)$/i
const framework = /^(torch|torchvision|torchaudio|triton|nvidia-.*)$/

type Requirements = {
  lines: string[]
  trainingFrameworks: string[]
  error?: string
}

function versionRange(raw: string) {
  const match = specifier.exec(raw.trim())
  if (!match || match[0].length !== raw.trim().length) return null
  const [, operator, version] = match
  if (version.includes('*') && version.includes('+')) return null
  if ((version.includes('*') || version.includes('+')) && operator !== '==' && operator !== '!=') return null
  if (operator === '~=' && !/^\d+(?:!\d+)?\.\d/.test(version)) return null
  return operator + version
}

export function projectRequirements(text: string): Requirements {
  const lines: string[] = []
  const first = new Map<string, number>()
  const trainingFrameworks: string[] = []
  function error(message: string): Requirements {
    return { lines: [], trainingFrameworks: [], error: message }
  }
  for (const [index, raw] of text.split(/\r?\n/).entries()) {
    const line = raw.split('#')[0].trim()
    if (!line) continue
    if (lines.length >= 80) return error('一次最多填写 80 个包。')
    const match = line.length <= 256 && distribution.exec(line)
    const ranges = match && match[2].trim() ? match[2].split(',').map(versionRange) : []
    if (!match || ranges.includes(null)) {
      return error('第 ' + (index + 1) + ' 行请填写包名或版本范围，如 numpy>=2,<3。')
    }
    const name = match[1]
    const key = normalizeName(name)
    if (first.has(key)) return error('第 ' + (index + 1) + ' 行和第 ' + first.get(key) + ' 行是同一个包，请合并。')
    first.set(key, index + 1)
    if (framework.test(key)) trainingFrameworks.push(name)
    lines.push(name + ranges.join(','))
  }
  // The training runner accepts 16 KiB. Valid lines contain only ASCII, plus
  // the trailing newline added by the downloader. Comments are not exported.
  if (lines.join('\n').length + 1 > 16384) return error('清单超过 16 KiB，请缩短包名或版本范围。')
  return { lines, trainingFrameworks }
}

export function installCommand(requirements: Requirements) {
  return requirements.lines.length
    ? 'python -m pip install ' + requirements.lines.map(line => "'" + line + "'").join(' ')
    : 'python -m pip install -r requirements.txt'
}
