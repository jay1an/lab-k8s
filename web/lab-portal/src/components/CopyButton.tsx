import { useState } from 'react'

/**
 * Copies a stable identifier without showing it in the primary layout.
 * Clipboard access can be denied; the value stays selectable in the details
 * block as a fallback.
 */
export function CopyButton({ value, label = 'Copy ID' }: { value: string; label?: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')

  const copy = async () => {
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
    <button type="button" className="btn btn-small btn-ghost" onClick={copy} aria-live="polite">
      {state === 'copied' ? 'Copied' : state === 'failed' ? 'Select the value to copy' : label}
    </button>
  )
}
