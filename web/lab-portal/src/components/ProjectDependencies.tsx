import { useRef, useState } from 'react'
import { Download, FileUp } from 'lucide-react'
import { installCommand, projectRequirements } from '../lib/projectRequirements'
import { CopyButton } from './CopyButton'

export function useDependencyEditor() {
  const [text, setText] = useState('')
  const [fileError, setFileError] = useState('')
  const [loading, setLoading] = useState(false)
  const version = useRef(0)
  const parsed = projectRequirements(text)

  function onChange(value: string) {
    version.current++
    setFileError('')
    setLoading(false)
    setText(value)
  }

  async function readFile(file: File) {
    const next = ++version.current
    setLoading(true)
    try {
      if (file.size > 65536) {
        setFileError('文件超过 64 KiB，请只粘贴需要的包名和版本。')
        return
      }
      const contents = await file.text()
      if (next === version.current) onChange(contents)
    } catch {
      if (next === version.current) setFileError('文件读取失败，请直接粘贴依赖。')
    } finally {
      if (next === version.current) setLoading(false)
    }
  }
  return { text, onChange, readFile, loading, parsed, error: fileError || parsed.error }
}

export function ProjectDependencies({ editor }: { editor: ReturnType<typeof useDependencyEditor> }) {
  const { text, onChange, readFile, loading, parsed, error } = editor
  const contents = parsed.lines.join('\n') + '\n'
  return <div className="env-recipe">
    <div className="env-recipe-head">
      <label htmlFor="project-dependencies">额外的 Python 包</label>
      <label className="btn btn-ghost btn-small env-file">
        <FileUp aria-hidden />导入 requirements.txt
        <input type="file" accept=".txt,text/plain" disabled={loading}
          onChange={e => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (file) void readFile(file)
          }} />
      </label>
    </div>
    <textarea id="project-dependencies" rows={4} spellCheck={false} autoCapitalize="off"
      placeholder={'numpy>=2,<3\nmatplotlib\npandas==2.3.3'} value={text} disabled={loading}
      aria-invalid={!!error} aria-describedby="requirements-help"
      onChange={e => onChange(e.target.value)} />
    <p id="requirements-help" role={error ? 'alert' : undefined}>
      {error || '每行一个包，运行命令后才会安装。'}
    </p>
    {!error && !loading && <>
      <div className="env-recipe-head">
        <strong>{parsed.lines.length ? '在工作区终端运行' : '项目已有 requirements.txt'}</strong>
        <CopyButton value={installCommand(parsed)} label="复制安装命令" />
      </div>
      <code className="env-command">{installCommand(parsed)}</code>
      <p>工作区重启后保留已安装的包。更换基础环境需重装。</p>
      {parsed.lines.length > 0 && <div className="env-recipe-export">
        <a className="btn btn-secondary btn-small" href={'data:text/plain;charset=utf-8,' + encodeURIComponent(contents)}
          download="requirements.txt"><Download aria-hidden />下载 requirements.txt</a>
        <p>放在项目根目录，独立训练时勾选安装依赖。</p>
        {parsed.trainingFrameworks.length > 0 &&
          <p className="env-framework-note">独立训练使用预装框架，请先核对 {parsed.trainingFrameworks.join('、')} 的版本。需要更换框架时请申请新环境。</p>}
      </div>}
    </>}
  </div>
}
