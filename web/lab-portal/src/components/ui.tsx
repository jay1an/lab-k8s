import type { ReactNode } from 'react'
import { useEffect, useLayoutEffect, useRef } from 'react'
import { ApiError } from '../api'
import { copy, errorCopy } from '../i18n/zh'
import { coderLoginHref } from '../lib/session'

export type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'danger'

export function Pill({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`pill pill-${tone}`}>{children}</span>
}

export function Alert({
  tone = 'info',
  title,
  children,
  action,
}: {
  tone?: Tone
  title?: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className={`alert alert-${tone}`} role={tone === 'danger' ? 'alert' : 'status'}>
      <div className="alert-body">
        {title ? <strong className="alert-title">{title}</strong> : null}
        {children ? <div className="alert-text">{children}</div> : null}
      </div>
      {action ? <div className="alert-action">{action}</div> : null}
    </div>
  )
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {description ? <p className="page-subtitle">{description}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  )
}

export function Section({
  title,
  description,
  actions,
  children,
}: {
  title: string
  description?: ReactNode
  actions?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          {description ? <p className="panel-subtitle">{description}</p> : null}
        </div>
        {actions ? <div className="panel-actions">{actions}</div> : null}
      </div>
      {children}
    </section>
  )
}

export function EmptyState({ title, hint, action }: { title: string; hint?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <p className="empty-title">{title}</p>
      {hint ? <p className="empty-hint">{hint}</p> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  )
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div aria-hidden="true" className="skeleton-stack">
      {Array.from({ length: lines }).map((_, index) => (
        <div key={index} className={`skeleton skeleton-line skeleton-line-${(index % 3) + 1}`} />
      ))}
    </div>
  )
}

export function LoadingPage({ label = copy.common.loading }: { label?: string }) {
  return (
    <div className="loading-page" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({ error, onRetry, compact = false }: { error: unknown; onRetry?: () => void; compact?: boolean }) {
  const detail = error instanceof ApiError ? error : null
  const text = errorCopy(detail)
  const isSession = detail?.status === 401 || detail?.code === 'UNAUTHENTICATED'

  return (
    <div className={`error-state${compact ? ' error-state-compact' : ''}`} role="alert">
      <div className="error-icon" aria-hidden="true">
        !
      </div>
      <div className="error-body">
        <p className="error-title">{text.title}</p>
        <p className="error-message">{text.body}</p>
        {detail ? (
          <details className="error-details">
            <summary>技术详情</summary>
            <dl className="error-meta">
            {text.code ? (
              <>
                <dt>{copy.errors.code}</dt>
                <dd>{text.code}</dd>
              </>
            ) : null}
            {detail.status ? (
              <>
                <dt>{copy.errors.http}</dt>
                <dd>{detail.status}</dd>
              </>
            ) : null}
            {detail.requestId ? (
              <>
                <dt>{copy.errors.requestId}</dt>
                <dd className="mono">{detail.requestId}</dd>
              </>
            ) : null}
          </dl>
          </details>
        ) : null}
        {isSession ? (
          <a className="btn btn-secondary" href={coderLoginHref()}>
            {copy.errors.signIn}
          </a>
        ) : onRetry ? (
          <button type="button" className="btn btn-secondary" onClick={onRetry}>
            {copy.common.retry}
          </button>
        ) : null}
      </div>
    </div>
  )
}

export function Modal({
  dismissDisabled = false,
  title,
  description,
  onClose,
  children,
  footer,
}: {
  title: string
  description?: ReactNode
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
  dismissDisabled?: boolean
}) {
  const dialogRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef(onClose)
  // A controlled input can change onClose on every keypress. Only focus on mount.
  useLayoutEffect(() => { closeRef.current = onClose }, [onClose])

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const node = dialogRef.current
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const focusables = (): HTMLElement[] =>
      Array.from(
        node?.querySelectorAll<HTMLElement>(
          'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ) ?? [],
      )
    const items = focusables()
    const first = items.find(item => item.hasAttribute('data-initial-focus')) ?? items[0] ?? node
    first?.focus()

    const onKey = (event: KeyboardEvent) => {
      if (event.isComposing || event.defaultPrevented) return
      if (event.key === 'Escape') {
        event.preventDefault()
        closeRef.current()
        return
      }
      if (event.key !== 'Tab') return
      const items = focusables()
      if (items.length === 0) return
      const firstItem = items[0]!
      const lastItem = items[items.length - 1]!
      if (!node?.contains(document.activeElement)) {
        event.preventDefault()
        if (event.shiftKey) lastItem.focus()
        else firstItem.focus()
      } else if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault()
        lastItem.focus()
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault()
        firstItem.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = overflow
      previous?.focus?.()
    }
  }, [])

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} ref={dialogRef} tabIndex={-1}>
        <div className="modal-head">
          <div>
            <h2>{title}</h2>
            {description ? <p className="panel-subtitle">{description}</p> : null}
          </div>
          <button type="button" className="icon-button" aria-label={copy.common.close} onClick={onClose} disabled={dismissDisabled}>
            ×
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer ? <div className="modal-footer">{footer}</div> : null}
      </div>
    </div>
  )
}

export function Field({
  label,
  hint,
  children,
  required,
}: {
  label: string
  hint?: ReactNode
  children: ReactNode
  required?: boolean
}) {
  return (
    <label className="field">
      <span className="field-label">
        {label}
        {required ? (
          <span className="required" aria-hidden="true">
            {' '}
            *
          </span>
        ) : null}
      </span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  )
}

export function DefinitionList({ items }: { items: Array<{ term: string; value: ReactNode }> }) {
  return (
    <dl className="definitions">
      {items.map((item) => (
        <div key={item.term} className="definition">
          <dt>{item.term}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Unknown() {
  return (
    <span className="unknown" title="后端未提供该数值，它并不等于 0。">
      {copy.common.unknown}
    </span>
  )
}
