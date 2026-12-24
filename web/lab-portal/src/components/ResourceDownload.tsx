import { useState } from 'react'
import { CopyButton } from './CopyButton'

type Source = 'GitHub' | 'Hugging Face' | '魔搭'
type Repo = { source: Source; id: string }

// Only canonical, public repository paths can become shell arguments.
// Never accept shell syntax, URL credentials, query strings or redirects here.
const segment = /^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}$/
function validPart(part: string) {
  return segment.test(part) && !part.includes('..') && !part.endsWith('.')
}

export function parseRepo(raw: string): Repo | undefined {
  const path = raw.trim().replace(/\/$/, '')
  const parts = path.match(/^https:\/\/(github\.com|huggingface\.co|(?:www\.)?modelscope\.cn\/models)\/([^/]+)\/([^/]+)$/)
  if (!parts) return
  const [, host, owner, name] = parts
  const source = host === 'github.com' ? 'GitHub' : host === 'huggingface.co' ? 'Hugging Face' : '魔搭'
  const repo = source === 'GitHub' ? name.replace(/\.git$/, '') : name
  if (!validPart(owner) || !validPart(repo)) return
  if (source === 'Hugging Face' && ['datasets', 'spaces', 'collections'].includes(owner)) return
  return { source, id: owner + '/' + repo }
}

function command(repo: Repo, git: boolean, file: string) {
  const { source, id } = repo
  if (source === 'GitHub') {
    if (git) return 'git clone --depth 1 -- https://github.com/' + id + '.git'
    return 'curl -q -fL --proto =https --connect-timeout 8 --retry 3 --no-clobber --remove-on-error -o '
      + id.replace('/', '-') + '.zip https://codeload.github.com/' + id + '/zip/HEAD'
  }
  if (file && !file.split('/').every(validPart)) return
  const hub = source === 'Hugging Face'
  const tool = hub ? 'hf' : 'modelscope'
  const pkg = hub ? 'huggingface_hub==2.8.0' : 'modelscope==1.40.3'
  const download = hub ? 'hf download ' : 'modelscope download --model '
  return [
    'tools="$HOME/.local/share/lab-download/' + tool + '"',
    'python -m venv "$tools"',
    '"$tools/bin/python" -m pip install --only-binary=:all: ' + pkg,
    '"$tools/bin/' + download + id + (file ? ' ' + file : '')
      + (hub ? ' --local-dir ' : ' --local_dir ') + './' + tool + '/' + id,
  ].join(' &&\n')
}

export function ResourceDownload() {
  const [input, setInput] = useState('')
  const [file, setFile] = useState('')
  const [git, setGit] = useState(false)
  const [other, setOther] = useState(false)
  const repo = parseRepo(input)
  const model = repo && repo.source !== 'GitHub'
  const source = model && other ? repo.source === '魔搭' ? 'Hugging Face' : '魔搭' : repo?.source
  const script = repo && source && command({ ...repo, source }, git, file.trim())
  function change(raw: string) {
    setInput(raw)
    setFile('')
    setGit(false)
    setOther(false)
  }

  return <div className="resource-download">
    <label>公开仓库或模型主页
      <input type="url" placeholder="粘贴 GitHub、Hugging Face 或魔搭链接"
        autoComplete="off" spellCheck={false} maxLength={300}
        value={input} onChange={e => change(e.target.value)} />
    </label>
    {!input.trim() ? <div className="download-samples">试一试
      <button type="button" onClick={() => change('https://github.com/octocat/Hello-World')}>示例仓库</button>
      <button type="button" onClick={() => {
        change('https://modelscope.cn/models/Qwen/Qwen2.5-0.5B')
        setFile('config.json')
      }}>模型配置</button>
    </div> : !repo ? <p role="alert">请用 https 开头的项目主页链接，去掉子路径和查询参数。</p> : null}
    {repo && (model ? <>
      <div className="help-method" role="group" aria-label="模型来源">
        {(['魔搭','Hugging Face'] as const).map(site =>
          <button key={site} type="button" aria-pressed={source === site}
            onClick={() => setOther(repo.source !== site)}>{site}</button>)}
      </div>
      {other && <p>不同平台的同名模型可能有差异。请先
        <a href={(source === '魔搭' ? 'https://modelscope.cn/models/' : 'https://huggingface.co/') + repo.id}
          target="_blank" rel="noreferrer">核对模型主页</a>。</p>}
      <label>指定文件（可选）
        <input type="text" value={file} placeholder="例如 config.json，留空下载整个模型"
          spellCheck={false} autoComplete="off" maxLength={260} onChange={e => setFile(e.target.value)} />
      </label>
      {!script && <p role="alert">请填仓库内的相对路径，只使用英文字母、数字、点、短横线、下划线和斜杠。</p>}
    </> : <div className="help-method" role="group" aria-label="代码下载方式">
      <button type="button" aria-pressed={!git} onClick={() => setGit(false)}>下载 ZIP</button>
      <button type="button" aria-pressed={git} onClick={() => setGit(true)}>Git 克隆</button>
    </div>)}
    {script && <>
      <p>在工作区终端运行。{model && '下载工具独立安装，模型保存在当前目录下。'}</p>
      <div className="help-example">
        <code dir="ltr">{script}</code>
        <CopyButton label="复制下载命令" value={script} />
      </div>
    </>}
  </div>
}
