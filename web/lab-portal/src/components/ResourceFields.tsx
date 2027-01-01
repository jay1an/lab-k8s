import { Minus, Plus } from 'lucide-react'
import type { ApplicationFields, requestInput } from '../lib/requestInput'
import { Field } from './ui'

interface Props {
  change: (field: keyof ApplicationFields, value: string) => void
  input: ReturnType<typeof requestInput>
  selector: React.ReactNode
  fixed: boolean
  capacityKnown: boolean
  attempted: boolean
}

export function ResourceFields({ change, input, selector, fixed, capacityKnown, attempted }: Props) {
  const discrete = input.counts && input.counts.length < input.maxCards ? input.counts : null
  const { vcpu, memory, gpu, duration } = input.fields
  const { cards, validCount, validTime, maxDuration, cpu, task, maxCards, maxHours } = input
  return (
    <>
      <div className="application-pair">
        {selector}
        {cpu || fixed ? null : (
          <div className="field">
            <label className="field-label" htmlFor="card-count">
              {task ? '显卡总数' : '额外整卡数'}
            </label>
            {task && discrete ? (
              <select id="card-count" aria-label="显卡总数" value={gpu} onChange={event => change('gpu', event.target.value)}>
                {!validCount && <option disabled value={gpu}>重新选择张数</option>}
                {discrete.map(n => <option key={n} value={n}>{n} 张</option>)}
              </select>
            ) : <div className="card-quantity">
              <button
                type="button"
                className="btn btn-ghost"
                aria-label="减少一张"
                disabled={!validCount || cards <= 1}
                onClick={() => {
                  change('gpu', String(cards - 1))
                }}
              >
                <Minus />
              </button>
              <input
                id="card-count"
                type="number"
                aria-label={task ? '显卡总数' : '整卡数量'}
                value={gpu}
                min={1}
                max={maxCards}
                step={1}
                aria-invalid={attempted && !validCount}
                onChange={(event) => change('gpu', event.target.value)}
              />
              <button
                type="button"
                className="btn btn-ghost"
                aria-label="增加一张"
                disabled={!validCount || cards >= maxCards}
                onClick={() => {
                  change('gpu', String(cards + 1))
                }}
              >
                <Plus />
              </button>
            </div>}
            {task && !discrete && <span className="muted small">最多 {maxCards} 张</span>}
            {!task && capacityKnown && <span className="muted small">最多可额外申请 {maxCards} 张</span>}
          </div>
        )}
      </div>
      {cpu && (
        <div className="application-pair">
          <Field label="CPU（vCPU）">
            <input
              type="number"
              min={0.25}
              max={64}
              step={0.25}
              value={vcpu}
              onChange={(event) => change('vcpu', event.target.value)}
            />
          </Field>
          <Field label="内存（GiB）">
            <input
              type="number"
              min={0.5}
              max={512}
              step={0.5}
              value={memory}
              onChange={(event) => change('memory', event.target.value)}
            />
          </Field>
        </div>
      )}
      <div className="field">
        <label htmlFor="request-hours" className="field-label">
          {task ? '运行时长（分钟）' : '时长（小时）'}
        </label>
        <div className="application-hours">
          <input
            id="request-hours"
            type="number"
            min={1}
            max={maxDuration}
            step={task ? 1 : 'any'}
            value={duration}
            aria-invalid={attempted && !validTime}
            onChange={(event) => change('duration', event.target.value)}
          />
          <div role="group" aria-label="常用时长">
            {(task ? [1, 2, 4, 8] : [1, 6, 12, 24, 72])
              .filter((n) => n <= maxHours)
              .map((n) => (
                <button
                  type="button"
                  key={n}
                  aria-pressed={+duration === (task ? n * 60 : n)}
                  onClick={() => {
                    change('duration', String(task ? n * 60 : n))
                  }}
                >
                  {n} 小时
                </button>
              ))}
          </div>
        </div>
        {task && <span className="muted small">训练结束后自动释放显卡</span>}
      </div>
    </>
  )
}
