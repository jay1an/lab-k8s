import type { ReactNode } from 'react'
import { useEffect, useRef } from 'react'
import { ApiError } from '../api'
import { UNKNOWN } from '../lib/format'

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

export function LoadingPage({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="loading-page" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

export function errorTitle(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'NETWORK' || error.status === 0) return 'Lab API is unreachable'
    if (error.status === 401 || error.code === 'UNAUTHENTICATED') return 'Session expired'
    if (error.status === 403 || error.code === 'ACCESS_DENIED') return 'Permission denied'
    if (error.code === 'UNAVAILABLE' || error.status >= 500) return 'Lab API is unavailable'
    if (error.status === 404 || error.code === 'NOT_FOUND') return 'Not found'
    if (error.status === 429 || error.code === 'RATE_LIMITED') return 'Too many requests'
    return 'Request failed'
  }
  return 'Something went wrong'
}

export function ErrorState({ error, onRetry, compact = false }: { error: unknown; onRetry?: () => void; compact?: boolean }) {
  const detail = error instanceof ApiError ? error : null
  return (
    <div className={`error-state${compact ? ' error-state-compact' : ''}`} role="alert">
      <div className="error-icon" aria-hidden="true">
        !
      </div>
      <div className="error-body">
        <p className="error-title">{errorTitle(error)}</p>
        <p className="error-message">
          {detail?.message ?? 'The portal could not complete this request. Nothing was changed.'}
        </p>
        {detail ? (
          <dl className="error-meta">
            {detail.code ? (
              <>
                <dt>Code</dt>
                <dd>{detail.code}</dd>
              </>
            ) : null}
            {detail.status ? (
              <>
                <dt>HTTP</dt>
                <dd>{detail.status}</dd>
              </>
            ) : null}
            {detail.requestId ? (
              <>
                <dt>Request ID</dt>
                <dd className="mono">{detail.requestId}</dd>
              </>
            ) : null}
          </dl>
        ) : null}
        <p className="error-hint">
          {detail?.retryable
            ? 'This error is usually transient; retry is safe. Writes are idempotent on the server.'
            : detail?.status === 401 || detail?.code === 'UNAUTHENTICATED'
              ? 'Sign in again through Coder; the portal never stores your session token.'
              : 'If this persists, contact a platform admin and include the request ID above.'}
        </p>
        {detail?.status === 401 || detail?.code === 'UNAUTHENTICATED' ? (
          <a className="btn btn-secondary" href="/">
            Sign in with Coder
          </a>
        ) : null}
        {onRetry ? (
          <button type="button" className="btn btn-secondary" onClick={onRetry}>
            Try again
          </button>
        ) : null}
      </div>
    </div>
  )
}

export function Modal({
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
}) {
  const dialogRef = useRef<HTMLDivElement>(null)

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
    const first = focusables()[0]
    ;(first ?? node)?.focus()

    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose()
        return
      }
      if (event.key !== 'Tab') return
      const items = focusables()
      if (items.length === 0) return
      const firstItem = items[0]!
      const lastItem = items[items.length - 1]!
      if (event.shiftKey && document.activeElement === firstItem) {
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
  }, [onClose])

  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} ref={dialogRef} tabIndex={-1}>
        <div className="modal-head">
          <div>
            <h2>{title}</h2>
            {description ? <p className="panel-subtitle">{description}</p> : null}
          </div>
          <button type="button" className="icon-button" aria-label="Close" onClick={onClose}>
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
        {required ? <span className="required" aria-hidden="true"> *</span> : null}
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
    <span className="unknown" title="The backend did not report this value; it is not zero.">
      {UNKNOWN}
    </span>
  )
}
