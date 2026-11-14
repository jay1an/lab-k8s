import { useState } from 'react'
import { copy } from '../i18n/zh'

/**
 * 复制稳定标识或命令。剪贴板可能被浏览器拒绝，此时提示手动选择，
 * 不谎报“已复制”。
 */
export function CopyButton({ value, label = copy.common.copyId, copiedLabel = copy.common.copied }: { value: string; label?: string; copiedLabel?: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')

  const write = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value)
      } else {
        throw new Error('clipboard unavailable')
      }
      setState('copied')
      window.setTimeout(() => setState('idle'), 1800)
    } catch {
      setState('failed')
      window.setTimeout(() => setState('idle'), 2400)
    }
  }

  return (
    <button type="button" className="btn btn-small btn-ghost" onClick={write} aria-live="polite">
      {state === 'copied' ? copiedLabel : state === 'failed' ? copy.common.selectToCopy : label}
    </button>
  )
}
