import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import type { PersonalImage, PersonalImageCapabilities } from '../api/personal_images'
import { importRequest, type ImageDraft } from '../lib/image_import'
import { personalImageErrorMessage, uploadPersonalImageFile } from '../lib/personal_image_upload'
import { usePortal } from '../portal/PortalProvider'

type Phase =
  | 'editing'
  | 'creating'
  | 'uploading'
  | 'paused'
  | 'confirming'
  | 'cancelling'
  | 'finished'
  | 'stale'

// Only one attempt owns the dialog. Aborted requests can finish after the
// user has resumed the same image, including during a retry delay.
export function useImageImport(
  initial: PersonalImage | null,
  limits: PersonalImageCapabilities,
  onChanged: () => void,
) {
  const { api } = usePortal()
  const [item, setItem] = useState(initial)
  const [phase, setPhase] = useState<Phase>('editing')
  const [offset, setOffset] = useState(initial?.offset ?? 0)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(false)
  const active = useRef<AbortController | null>(null)
  const creation = useRef<{ payload: string; key: string } | null>(null)

  useEffect(() => () => active.current?.abort(), [])

  function interrupt() {
    active.current?.abort()
    active.current = null
  }

  const waiting = phase === 'creating' || phase === 'cancelling' || phase === 'confirming'
  const closed = phase === 'finished' || phase === 'stale'

  async function submit(draft: ImageDraft) {
    if (active.current || closed || waiting) return
    const attempt = new AbortController()
    active.current = attempt
    const { signal } = attempt
    let current = item
    setError('')
    try {
      if (!current) {
        const request = importRequest(draft, limits)
        if (!api.createPersonalImage) throw new Error('当前环境不支持个人镜像导入。')
        setPhase('creating')
        // A lost creation response must not allocate a second upload.
        const payload = JSON.stringify(request)
        if (creation.current?.payload !== payload) creation.current = { payload, key: crypto.randomUUID() }
        current = await api.createPersonalImage(request, creation.current.key)
        if (signal.aborted) return
        setItem(current)
        setOffset(current.offset)
      }
      if (current.source === 'upload' && current.status === 'uploading') {
        if (!draft.file) throw new Error('请选择原镜像文件继续上传。')
        setPhase('uploading')
        current = await uploadPersonalImageFile(api, current, draft.file, limits.chunk_bytes, {
          signal,
          onProgress(next, total) {
            if (signal.aborted) return
            setOffset(next)
            if (next === total) setPhase('confirming')
          },
        })
        if (signal.aborted) return
        setItem(current)
      }
      setPhase('finished')
      onChanged()
    } catch (reason) {
      if (signal.aborted) return
      // Explicit server failures may have a stored response. Only reuse
      // the request key if a creation result was actually lost.
      if (!current && reason instanceof ApiError && !reason.uncertainWrite && reason.status !== 0)
        creation.current = null
      setRetry(true)
      setError(personalImageErrorMessage(reason))
      setPhase('editing')
    } finally {
      if (active.current === attempt) active.current = null
    }
  }

  function pause() {
    if (phase !== 'uploading') return
    interrupt()
    setPhase('paused')
    setRetry(false)
  }

  async function cancel() {
    if (phase !== 'uploading' || !item || item.status !== 'uploading' || !api.revokePersonalImage) return
    interrupt()
    const attempt = new AbortController()
    active.current = attempt
    setPhase('cancelling')
    try {
      const result = await api.revokePersonalImage(item.id, crypto.randomUUID(), 'uploading')
      if (attempt.signal.aborted) return
      setItem(result)
      setPhase('finished')
    } catch (reason) {
      if (attempt.signal.aborted) return
      setError(personalImageErrorMessage(reason))
      setPhase(reason instanceof ApiError && reason.status === 409 ? 'stale' : 'paused')
    } finally {
      if (active.current === attempt) active.current = null
      if (!attempt.signal.aborted) onChanged()
    }
  }

  function close(onClose: () => void) {
    if (waiting) return
    interrupt()
    if (item && !closed) onChanged()
    onClose()
  }

  return {
    phase,
    item,
    offset,
    error,
    retry,
    waiting,
    closed,
    submit,
    pause,
    close,
    cancel: api.revokePersonalImage ? cancel : null,
    clearError: () => setError(''),
  }
}
