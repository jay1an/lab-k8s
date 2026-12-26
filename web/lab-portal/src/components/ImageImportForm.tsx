import { useState } from 'react'
import { CloudUpload, FileArchive, LockKeyhole } from 'lucide-react'
import type { PersonalImageCapabilities, PersonalImagePool, PersonalImageSource } from '../api/personal_images'
import { formatBytes } from '../lib/format'
import { chooseImageFile, type ImageDraft } from '../lib/image_import'
import { Field } from './ui'

function FilePicker({
  file,
  limit,
  resume,
  select,
}: {
  file: File | null
  limit: number
  resume: boolean
  select: (file: File) => void
}) {
  const [over, setOver] = useState(false)
  return (
    <label
      className="image-picker"
      data-over={over}
      data-selected={Boolean(file)}
      onDragOver={(event) => {
        event.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault()
        setOver(false)
        const next = event.dataTransfer.files[0]
        if (next) select(next)
      }}
    >
      <input
        type="file"
        className="sr-only"
        accept=".tar"
        aria-label="选择镜像文件"
        onChange={(event) => {
          const next = event.target.files?.[0]
          if (next) select(next)
          event.target.value = ''
        }}
      />
      {file ? (
        <>
          <FileArchive size={24} aria-hidden />
          <span>
            <strong>{file.name}</strong>
            <small>{formatBytes(file.size)}</small>
          </span>
          <span>更换文件</span>
        </>
      ) : (
        <>
          <CloudUpload size={27} aria-hidden />
          <strong>
            {resume ? '重新选择原文件' : '选择镜像文件'}
            <span>或拖到这里</span>
          </strong>
          <small>
            {resume ? '核对已上传的部分后继续' : 'Docker save / OCI · .tar · 最大 ' + formatBytes(limit)}
          </small>
        </>
      )}
    </label>
  )
}

export function ImageImportForm({
  limits,
  draft,
  resume,
  change,
}: {
  limits: PersonalImageCapabilities
  draft: ImageDraft
  resume: boolean
  change: (next: ImageDraft) => void
}) {
  const filePicker = (
    <FilePicker
      file={draft.file}
      limit={limits.max_bytes}
      resume={resume}
      select={(file) => change(chooseImageFile(draft, file))}
    />
  )
  if (resume) return filePicker
  const registries = limits.registries ?? []
  return (
    <>
      <div className="image-fields">
        <Field label="镜像名称" required>
          <input
            value={draft.name}
            maxLength={100}
            placeholder={draft.source === 'upload' ? '默认使用文件名' : '给镜像取个名字'}
            onChange={(event) => change({ ...draft, name: event.target.value })}
          />
        </Field>
        {!limits.cpu_only && (
          <Field label="资源池" required>
            <select
              value={draft.pool}
              onChange={(event) => change({ ...draft, pool: event.target.value as PersonalImagePool })}
            >
              <option value="cpu">CPU</option>
              <option value="gpu-standard">标准 GPU</option>
            </select>
          </Field>
        )}
        {registries.length > 0 && (
          <Field label="来源" required>
            <select
              value={draft.source}
              onChange={(event) => change({ ...draft, source: event.target.value as PersonalImageSource })}
            >
              <option value="upload">上传文件</option>
              <option value="registry">仓库引用</option>
            </select>
          </Field>
        )}
      </div>
      {draft.source === 'upload' ? (
        filePicker
      ) : (
        <Field label="仓库引用" required hint={'仅限公开仓库 · ' + registries.join('、')}>
          <input
            value={draft.reference}
            onChange={(event) => change({ ...draft, reference: event.target.value })}
            placeholder={registries[0] + 'image:tag'}
          />
        </Field>
      )}
      <div className="image-import-meta">
        {limits.cpu_only && <span>CPU</span>}
        {limits.private_only ? (
          <span>
            <LockKeyhole size={14} aria-hidden />
            仅本人可用
          </span>
        ) : (
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={draft.allowPublic}
              onChange={(event) => change({ ...draft, allowPublic: event.target.checked })}
            />
            允许管理员公开此镜像
          </label>
        )}
      </div>
    </>
  )
}
