import { Download, Gpu } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { TrainingLauncher, TrainingTier } from '../api/training'
import { environmentLabel, type hardwareSelection } from '../lib/trainingHardware'
import type { TrainingDraft } from '../lib/trainingInput'
import { ddp, fsdp } from '../examples'
import { Field } from './ui'
import './training-hardware.css'

type Selection = ReturnType<typeof hardwareSelection>

interface Props {
  draft: TrainingDraft
  update: (patch: Partial<TrainingDraft>) => void
  pending: boolean
  selection: Selection
  stale: boolean
}

const python = (source: string) => 'data:text/plain;charset=utf-8,' + encodeURIComponent(source)
const example = python(ddp)
const sharded = python(fsdp)

export function DDPDownload({ distributed = false }: { distributed?: boolean } = {}) {
  return <a className="task-ddp-download" href={example} download="train_ddp.py">
    <Download aria-hidden="true" />{distributed ? "下载 DDP 示例" : "下载双卡示例"}
  </a>
}

export function TrainingHardware({ draft, update, pending, selection, stale }: Props) {
  const { distributed, pairs, legacy, catalog, compatible, count, models, sample, maxCards, maxMemory, selected, ddp } = selection
  if (legacy) return <div className="task-hardware"><strong>NVIDIA T4 · 16 GB</strong><span>1 张 · PyTorch</span></div>
  const tier = draft.gpu_tier ?? 'standard'
  const tiers = [...new Set(catalog.map(p => p.gpu_tier))]
  const environments = [...new Map(catalog.filter(p => p.gpu_tier === tier).map(p => [p.environment, p])).values()]
  const countChoices = Array.from({length: maxCards}, (_, i) => i + 1)
  const memoryChoices = [...new Set([4, 8, 12, 16, 24, 32, 40, 48, 64, 80, 96, ...models.map(p =>
    Math.floor(p.visible_memory_mib / 1024))])].filter(v => v > 0 && v <= maxMemory).sort((a, b) => a - b)
  const ready = !stale && selection.capacity.ready
  const current = stale ? '空闲情况待更新' : selection.capacity.text
  const model = selected ?? (compatible.length === 1 ? compatible[0] : null)
  const changeCount = (gpu_count: number, pair = false) => {
    if (pair) {
      update({ gpu_count, node_count: 2, launcher: 'torchrun',
        command: draft.command.replace(/^ *(?:python|python3) +/, '') })
    } else {
      update({ gpu_count, node_count: undefined, launcher: gpu_count === 1 ? undefined :
        count > 1 ? draft.launcher : ddp ? undefined : 'python' })
    }
  }
  const groupChoice = distributed || pairs.length > 0

  return <div className="task-gpu">
    {(tiers.length > 1 || !tiers.includes(tier)) &&
      <Field label="资源池"><select aria-label="资源池" disabled={pending} value={tier}
        onChange={e => update({ gpu_tier: e.target.value as TrainingTier, gpu_type_id: undefined,
          environment: undefined, min_gpu_memory_gib: undefined })}>
        {tiers.map(t => <option value={t} key={t}>{t === 'premium' ? '高级 GPU' : '标准 GPU'}</option>)}
      </select></Field>}
    {(environments.length > 1 || (draft.environment && !models.length)) &&
      <Field label="训练环境"><select aria-label="训练环境" disabled={pending} value={draft.environment ?? environments[0]?.environment}
        onChange={e => update({ environment: e.target.value, gpu_type_id: undefined, min_gpu_memory_gib: undefined })}>
        {!models.length && <option disabled value={draft.environment}>原环境已下线</option>}
        {environments.map(p => <option key={p.environment} value={p.environment}>{environmentLabel(p)}</option>)}
      </select></Field>}
    <div className={groupChoice ? "task-gpu-choice has-pairs" : "task-gpu-choice"}>
      <Field label="显卡型号">
        <select aria-label="显卡型号" disabled={pending} value={draft.gpu_type_id ?? ''}
          onChange={e => update({ gpu_type_id: e.target.value || undefined, min_gpu_memory_gib: undefined })}>
          <option value="">自动选择</option>
          {draft.gpu_type_id && !selected && <option disabled value={draft.gpu_type_id}>原型号已下线</option>}
          {models.map(p => <option key={p.gpu_type_id} value={p.gpu_type_id}>{p.product} · {p.nominal_memory_gib} GB</option>)}
        </select>
      </Field>
      {groupChoice ? <div className="task-count">
        <span className="field-label">显卡数量</span>
        <div role="group" aria-label="显卡数量">
          {countChoices.map(n => <button type="button" key={n} disabled={pending} aria-pressed={!distributed && count === n}
            onClick={() => changeCount(n)}>{n} 张</button>)}
          {pairs.map(n => <button type="button" key={'pair-' + n} disabled={pending} aria-pressed={distributed && count === n}
            onClick={() => changeCount(n, true)}>双机 {n} 张</button>)}
        </div>
      </div> : maxCards <= 2 && count <= maxCards ?
        <div className="task-count">
          <span className="field-label">显卡数量</span>
          <div role="group" aria-label="显卡数量">{countChoices.map(n =>
            <button type="button" key={n} disabled={pending} aria-pressed={count === n}
              onClick={() => { if (n !== count) changeCount(n) }}>{n} 张</button>)}</div>
        </div> :
        <Field label="显卡数量">
          <select aria-label="显卡数量" value={count} disabled={pending} onChange={e => changeCount(Number(e.target.value))}>
            {count > maxCards && <option disabled value={count}>{count} 张不可用</option>}
            {countChoices.map(n => <option value={n} key={n}>{n} 张</option>)}
          </select>
        </Field>}
    </div>
    {sample && <div className="task-environment">
      <div className="task-env-line">
        <strong><Gpu aria-hidden="true" />{model ? model.product + ' · 每张可见 ' + model.visible_memory_mib / 1024 + ' GiB' :
          compatible.length + ' 种可选型号'}</strong>
        {current && <span className={ready ? 'task-ready' : ''}>{current}</span>}
      </div>
      <div className="task-env-line"><span>{environmentLabel(sample)}</span>
        <Link to="/resources" target="_blank" rel="noopener noreferrer">查看节点</Link>
      </div>
      <div className="task-env-line"><span>Python {sample.python} · cuDNN {sample.cudnn}</span>
        {!draft.gpu_type_id && <select className="task-vram" value={draft.min_gpu_memory_gib ?? 0}
          aria-label="单卡最低显存" disabled={pending}
          onChange={e => update({ min_gpu_memory_gib: Number(e.target.value) || undefined })}>
          <option value={0}>最低显存</option>
          {memoryChoices.map(n => <option key={n} value={n}>≥ {n} GiB/张</option>)}
        </select>}
      </div>
    </div>}
    {distributed && <div className="task-env-line task-distributed">
      <span>每台 {count / 2} 张卡 · torchrun</span>
      <div className="task-examples">
        <DDPDownload distributed />
        <a className="task-ddp-download" href={sharded} download="train_fsdp.py">
          <Download aria-hidden="true" />下载 FSDP 分片示例
        </a>
      </div>
    </div>}
    {!distributed && count > 1 && <div className="task-multi">
      <Field label="多卡启动方式">
        <select aria-label="多卡启动方式" value={draft.launcher ?? ''} disabled={pending}
          onChange={e => {
            const launcher = e.target.value as TrainingLauncher
            update({ launcher, command: launcher === 'torchrun' ? draft.command.replace(/^ *(?:python|python3) +/, '') : draft.command })
          }}>
          <option value="" disabled>选择脚本如何用卡</option>
          {ddp && <option value="torchrun">torchrun · 单机 DDP</option>}
          <option value="python">Python · 自行管理多卡</option>
        </select>
      </Field>
      <div className="task-env-line">
        <span>{draft.launcher === 'torchrun' ? '每张卡一个进程，脚本需支持 DDP。' :
          draft.launcher === 'python' ? '脚本只启动一次，需自行使用多张卡。' : '所有显卡将分配在同一台机器。'}</span>
        {ddp && <DDPDownload />}
      </div>
    </div>}
  </div>
}
