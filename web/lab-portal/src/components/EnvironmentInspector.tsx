import { useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import type { EnvironmentVersion, WorkspaceImage } from '../api/environments'
import { componentSummary, componentsFor, findPackages, type ImageComponents } from '../lib/environmentComponents'
import { InstallNotice, useProjectInstall } from '../portal/ProjectInstall'
import { environmentLaunch } from '../lib/workspace_catalog'
import { Modal } from './ui'
import { ProjectDependencies, useDependencyEditor } from './ProjectDependencies'
import './environment-inspector.css'

export interface BaseEnvironment {
  image: WorkspaceImage
  name: string
  version?: EnvironmentVersion
}

function ComponentList({ info }: { info: ImageComponents }) {
  const [term, setTerm] = useState('')
  const matches = findPackages(info, term)
  return <div className="env-inventory">
    <dl className="env-versions">
      {Object.entries(info.tools).map(([name, value]) =>
        <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
      <div><dt>系统</dt><dd>{info.os}</dd></div>
    </dl>
    <div className="env-filter">
      <h3>预装 Python 包 <span>{Object.keys(info.packages).length}</span></h3>
      <label>
        <input type="search" aria-label="搜索包名或版本" placeholder="搜索包名或版本" autoComplete="off"
          value={term} onChange={event => setTerm(event.target.value)} />
      </label>
    </div>
    {matches.length > 0
      ? <dl className="env-packages" aria-label="预装 Python 包">{matches.map(([name, version]) =>
        <div key={name}><dt>{name}</dt><dd>{version}</dd></div>)}</dl>
      : <p className="env-no-match" role="status">没有匹配的预装包</p>}
  </div>
}

interface InspectorProps {
  choices: BaseEnvironment[]
  custom?: boolean
  setup?: boolean
}

export function EnvironmentInspector({ choices, custom = false, setup = false }: InspectorProps) {
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(custom)
  const [selected, setSelected] = useState('')
  const editor = useDependencyEditor()
  const identity = ({ image }: BaseEnvironment) =>
    [image.template_slug, image.template_version_id, image.environment].join('/')
  const available = choices.filter(({ image, version }) => componentsFor(image, version))
  const option = selected ? available.find(item => identity(item) === selected) : available[0]
  const install = useProjectInstall(option?.image)
  if (available.length === 0) return null
  const ready = !editor.loading && !editor.error
  const hasExtras = editor.parsed.lines.length > 0
  const current = option && componentsFor(option.image, option.version)
  const label = custom ? '自定义环境' : '组件与版本'
  return <>
    <button type="button" className={custom ? 'btn btn-primary' : 'btn btn-ghost btn-small env-inspect'}
      aria-label={custom ? label : option?.name + ' ' + label} aria-haspopup="dialog"
      onClick={() => {
        if (setup) editor.onChange(install.requirements)
        setEditing(custom)
        setOpen(true)
      }}>{label}</button>
    {open && createPortal(
      <Modal title={custom ? '自定义环境' : option?.name || '基础环境已更新'}
        onClose={() => setOpen(false)}
        footer={<>
          {!setup && <Link to="/environments/request" className="btn btn-ghost btn-small">申请新环境</Link>}
          {!setup && option && ready && <Link className="btn btn-primary btn-small" to={environmentLaunch(option.image)}
            onClick={event => {
              if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey)
                install.prepare(editor.text)
            }}
            aria-label="用此基础环境创建工作区">创建工作区<ArrowRight aria-hidden /></Link>}
          {setup && <button type="button" className="btn btn-primary btn-small" disabled={!ready}
            onClick={() => {
              install.prepare(editor.text)
              setOpen(false)
            }}>{hasExtras ? '带上依赖清单' : '返回创建'}</button>}
        </>}>
        <div className="env-inspector">
          {custom && <label className="field"><span className="field-label">基础环境</span>
            <select value={option ? identity(option) : ''} onChange={e => setSelected(e.target.value)}>
              {!option && <option value="">请重新选择基础环境</option>}
              {available.map(entry => <option key={identity(entry)} value={identity(entry)}>{entry.name}</option>)}
            </select>
          </label>}
          {current && option ? <>
            {custom && <p className="env-base-tools">{componentSummary(current)}</p>}
            <div className="env-tabs" role="group" aria-label="环境信息">
              <button type="button" aria-pressed={!editing} onClick={() => setEditing(false)}>组件与版本</button>
              <button type="button" aria-pressed={editing} onClick={() => setEditing(true)}>自定义依赖</button>
            </div>
            {editing ? <ProjectDependencies editor={editor} /> :
              <ComponentList key={identity(option)} info={current} />}
          </> : <p role="status">原环境已更新，请重新选择。</p>}
        </div>
      </Modal>, document.body)}
  </>
}

export function SelectedEnvironment({ image }: { image: WorkspaceImage }) {
  const details = componentsFor(image)
  if (!details) return null
  return <>
    <div className="env-selection">
      <span>{componentSummary(details)}</span>
      <EnvironmentInspector key={details.image_digest} choices={[{ image, name: image.label }]} setup />
    </div>
    <InstallNotice image={image} />
  </>
}
