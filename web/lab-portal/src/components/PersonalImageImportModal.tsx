import { useState } from 'react'
import { Pause, Play } from 'lucide-react'
import {
  personalImageStatusLabel,
  personalImageStatusTone,
  type PersonalImage,
  type PersonalImageCapabilities,
} from '../api/personal_images'
import { useImageImport } from '../hooks/useImageImport'
import { formatBytes } from '../lib/format'
import { emptyImage } from '../lib/image_import'
import { ImageImportForm } from './ImageImportForm'
import { Alert, Modal } from './ui'
import './image-import.css'

export type PersonalImageImportTarget = { kind: 'new' } | { kind: 'resume'; item: PersonalImage }

function ImportResult({ item }: { item: PersonalImage }) {
  if (item.status === 'revoked') return <p role="status">已取消。</p>
  if (item.status === 'checking')
    return (
      <Alert tone="success">
        {item.source === 'upload' ? '已上传，正在自动检查。' : '已提交，正在自动检查。'}
        审核通过后可用于创建工作区。
      </Alert>
    )
  return (
    <Alert tone={personalImageStatusTone(item.status)} title={personalImageStatusLabel(item.status)}>
      {item.reason}
    </Alert>
  )
}

type Transfer = ReturnType<typeof useImageImport>

function UploadProgress({ transfer, total }: { transfer: Transfer; total: number }) {
  const { offset, phase } = transfer
  const percent = total ? Math.floor((100 * offset) / total) : 0
  const remaining = offset < total && formatBytes(offset) === formatBytes(total)
  const state = phase === 'paused' ? '已暂停' : phase === 'confirming' ? '正在确认' : '已上传'
  return (
    <div className="image-progress">
      <div>
        <span>
          {state}{' '}
          {remaining
            ? '· 还剩 ' + formatBytes(total - offset)
            : formatBytes(offset) + ' / ' + formatBytes(total)}
        </span>
        <strong>{percent}%</strong>
      </div>
      <progress aria-label="上传进度" value={offset} max={Math.max(total, 1)} />
    </div>
  )
}

function ImportActions({ transfer, close }: { transfer: Transfer; close: () => void }) {
  const { phase, item, closed, waiting } = transfer
  if (waiting)
    return (
      <span role="status" className="image-waiting">
        {phase === 'creating' ? '正在创建…' : phase === 'cancelling' ? '正在取消…' : '正在确认上传…'}
      </span>
    )
  if (phase === 'uploading')
    return (
      <>
        {transfer.cancel && (
          <button type="button" className="btn btn-ghost" onClick={transfer.cancel}>
            取消上传
          </button>
        )}
        {/* Keep this button distinct from Submit. Otherwise a click can
            submit the form after React switches the action to Resume. */}
        <button key="pause" type="button" className="btn btn-secondary" onClick={transfer.pause}>
          <Pause size={16} aria-hidden />
          暂停
        </button>
      </>
    )
  return (
    <>
      <button type="button" className={closed ? 'btn btn-primary' : 'btn btn-ghost'} onClick={close}>
        {item || closed ? '关闭' : '取消'}
      </button>
      {!closed && (
        <button key="submit" type="submit" className="btn btn-primary" form="personal-image-import">
          {phase === 'paused' && <Play size={16} aria-hidden />}
          {transfer.retry ? '重试' : item ? '继续上传' : '开始导入'}
        </button>
      )}
    </>
  )
}

export function PersonalImageImportModal({
  capabilities,
  target,
  onClose,
  onChanged,
}: {
  capabilities: PersonalImageCapabilities
  target: PersonalImageImportTarget
  onClose: () => void
  onChanged: () => void
}) {
  const initial = target.kind === 'resume' ? target.item : null
  const transfer = useImageImport(initial, capabilities, onChanged)
  const { item, phase, error, closed } = transfer
  const [draft, setDraft] = useState(emptyImage)
  const close = () => transfer.close(onClose)
  return (
    <Modal
      title={initial && !closed ? '继续上传镜像' : '导入镜像'}
      onClose={close}
      dismissDisabled={transfer.waiting}
      footer={<ImportActions transfer={transfer} close={close} />}
    >
      <form
        id="personal-image-import"
        className="image-import"
        onSubmit={(event) => {
          event.preventDefault()
          void transfer.submit(draft)
        }}
      >
        {item && <strong className="image-import-name">{item.name}</strong>}
        {error && <Alert tone="danger">{error}</Alert>}
        {item && phase === 'finished' && <ImportResult item={item} />}
        {item && !closed && !error && (
          <UploadProgress transfer={transfer} total={item.size_bytes ?? draft.file?.size ?? 0} />
        )}
        {phase === 'editing' && (
          <ImageImportForm
            limits={capabilities}
            resume={Boolean(item)}
            draft={draft}
            change={(next) => {
              setDraft(next)
              transfer.clearError()
            }}
          />
        )}
        {phase === 'paused' && !error && (
          <span className="muted small" role="status">
            进度已保留。关闭后可重新选择原文件继续。
          </span>
        )}
      </form>
    </Modal>
  )
}
