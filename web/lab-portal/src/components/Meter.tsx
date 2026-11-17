export function Meter({
  label,
  value,
  max,
  format,
  compact = false,
  unknown = '待采集',
}: {
  label: string
  value: number | null | undefined
  max: number | null | undefined
  format: (value: number) => string
  compact?: boolean
  unknown?: string
}) {
  const known = typeof value === 'number' && typeof max === 'number' && Number.isFinite(value) && Number.isFinite(max) && max > 0
  const percent = known ? Math.max(0, Math.min(100, (value / max) * 100)) : null
  return (
    <div className={`meter${compact ? ' meter-compact' : ''}`}>
      <div className="meter-head">
        <span>{label}</span>
        <span className="muted small">{known ? `${format(value)} / ${format(max)}` : unknown}</span>
      </div>
      <div
        className="meter-track"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent === null ? undefined : Math.round(percent)}
      >
        <span className="meter-fill" style={{ width: percent === null ? '0%' : `${percent}%` }} />
      </div>
    </div>
  )
}
