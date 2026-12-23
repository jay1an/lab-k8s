import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { copy } from '../i18n/zh'

export function CopyButton({ value, label = copy.common.copyId, copiedLabel = copy.common.copied }: { value: string; label?: string; copiedLabel?: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'manual'>('idle')
  const field = useRef<HTMLTextAreaElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const seq = useRef(0)
  useEffect(() => {
    setState('idle')
    return () => { seq.current++ }
  }, [value])
  useEffect(() => {
    if (state === 'manual') {
      field.current?.focus()
      field.current?.select()
    } else if (state === 'copied') {
      const timeout = window.setTimeout(() => setState('idle'), 1800)
      return () => clearTimeout(timeout)
    }
  }, [state])
  const write = async () => {
    const attempt = ++seq.current
    try {
      await navigator.clipboard.writeText(value)
      if (attempt === seq.current) setState('copied')
    } catch {
      if (attempt === seq.current) setState('manual')
    }
  }
  const dismiss = () => {
    seq.current++
    setState('idle')
    button.current?.focus()
  }
  return <>
    <button type="button" ref={button} className="btn btn-small btn-ghost" onClick={write} aria-live="polite">
      {state === 'copied' ? copiedLabel : label}
    </button>
    {state === 'manual' && <span className="copy-manual" onKeyDown={e => {
      if (e.key === 'Escape') { e.preventDefault(); dismiss() }
    }}>
      <textarea ref={field} readOnly aria-label={copy.common.selectToCopy} rows={2} value={value}
        onFocus={e => e.currentTarget.select()} spellCheck={false} />
      <button type="button" className="icon-button" onClick={dismiss} aria-label="关闭手动复制"><X /></button>
    </span>}
  </>
}
