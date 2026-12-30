import { useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApiError } from '../api/client'
import type { CreditEntry, CreditStatement } from '../api/credits'
import { useGPUCredits } from '../hooks/useGPUCredits'
import { useMutationKey } from '../hooks/useMutationKey'
import { assignedAt, balance, entryStatus, points, shiftMonth } from '../lib/gpuCredits'
import { formatDuration } from '../lib/format'
import { refreshPortalData } from '../lib/refresh'
import { usePortal } from '../portal/PortalProvider'
import { Alert, Field, Modal, Skeleton } from './ui'

function HistoryRow({ item, personal }: { item: CreditEntry; personal: boolean }) {
  const training = item.source === 'training'
  const model = item.gpu_type_id === 'tesla-t4-16gb' ? 'Tesla T4' : item.gpu_type_id
  return (
    <li>
      <details>
        <summary>
          <div>
            <strong>
              {training ? '独立训练' : 'GPU 工作区'} · {model} × {item.cards}
            </strong>
            <small>
              {assignedAt(item)} · {entryStatus(item)}
              {item.review ? ' · 待核对' : ''}
            </small>
          </div>
          <span>{item.points_per_hour ? points(item.used_point_seconds) + ' 分' : '费率待定'}</span>
          <ChevronRight size={16} aria-hidden />
        </summary>
        <div className="credit-line-detail">
          <span>运行 {formatDuration(item.card_seconds / item.cards)}</span>
          {item.points_per_hour > 0 && <span>每卡每小时 {item.points_per_hour} 分</span>}
          {item.queue_seconds > 0 && <span>排队 {formatDuration(item.queue_seconds)}（不计）</span>}
          {item.held_point_seconds > 0 && <span>预留 {points(item.held_point_seconds)} 分</span>}
          {item.returned_point_seconds > 0 && (
            <span>已释放预留 {points(item.returned_point_seconds)} 分</span>
          )}
          {item.waived_point_seconds > 0 && <span>已免计 {points(item.waived_point_seconds)} 分</span>}
          {personal && training && <Link to={'/training/' + encodeURIComponent(item.id)}>查看任务</Link>}
        </div>
      </details>
    </li>
  )
}

function Breakdown({ data, personal }: { data: CreditStatement; personal: boolean }) {
  return (
    <>
      <div className="credit-summary">
        <strong>{balance(data)}</strong>
        <span>
          月额度 {data.monthly_credits} 分
          {data.extra_credits > 0 ? ' · 追加 ' + data.extra_credits + ' 分' : ''}
        </span>
        <span>
          已用 {points(data.used_point_seconds)} 分 · 预留 {points(data.held_point_seconds)} 分
        </span>
      </div>
      {data.entry_count === 0 ? (
        <p className="muted">当月没有用卡记录。</p>
      ) : (
        <ul className="credit-lines">
          {data.items.map((item) => (
            <HistoryRow key={item.source + item.id} item={item} personal={personal} />
          ))}
        </ul>
      )}
      <p className="muted small">
        按显卡分配时的北京时间归月。排队不计，训练结束释放剩余预留。模拟用量不影响授权。
      </p>
    </>
  )
}

type Props = {
  owner?: string
  username?: string
  allowAddition?: boolean
  initialPeriod?: string
  close: () => void
}

export function CreditHistory({ owner, username, allowAddition, initialPeriod, close }: Props) {
  const [period, setPeriod] = useState(initialPeriod)
  const [cursors, setCursors] = useState<string[]>([])
  const query = useGPUCredits(owner, period, cursors.at(-1))
  const [addPeriod, setAddPeriod] = useState('')
  const [notice, setNotice] = useState('')
  const { data, error, loading } = query
  const jump = (to: string) => {
    setNotice('')
    setPeriod(to)
    setCursors([])
  }
  const next = data?.next_cursor
  if (owner && allowAddition && addPeriod)
    return (
      <Addition
        owner={owner}
        username={username}
        period={addPeriod}
        close={() => setAddPeriod('')}
        success={(message) => {
          setAddPeriod('')
          setNotice(message)
          refreshPortalData()
        }}
      />
    )
  return (
    <Modal
      title={(username ? '@' + username + ' · ' : '') + 'GPU 模拟明细'}
      onClose={close}
      footer={
        <>
          {owner && allowAddition && data && data.current_period === data.period && (
            <button type="button" className="btn btn-secondary" onClick={() => setAddPeriod(data.period)}>
              <Plus aria-hidden />
              本月追加
            </button>
          )}
          <button type="button" className="btn btn-primary" onClick={close}>
            完成
          </button>
        </>
      }
    >
      {notice && (
        <p role="status" className="credit-notice">
          {notice}
        </p>
      )}
      {error ? (
        <Alert
          tone="warning"
          action={
            <button className="btn btn-ghost" type="button" onClick={query.reload}>
              重试
            </button>
          }
        >
          无法读取该月用量。
        </Alert>
      ) : !data ? (
        <Skeleton lines={3} />
      ) : (
        <>
          <div className="credit-month">
            <button
              type="button"
              className="btn btn-secondary btn-small"
              disabled={loading || data.period <= '2000-01'}
              onClick={() => jump(shiftMonth(data.period, -1))}
            >
              <ChevronLeft aria-hidden />
              上月
            </button>
            <strong>{data.period}</strong>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              disabled={loading || data.period >= data.current_period}
              onClick={() => jump(shiftMonth(data.period, 1))}
            >
              下月
              <ChevronRight aria-hidden />
            </button>
          </div>
          <Breakdown data={data} personal={!owner} />
          {(cursors.length > 0 || next) && (
            <div className="credit-month">
              <button
                type="button"
                className="btn btn-ghost btn-small"
                disabled={loading || cursors.length === 0}
                onClick={() => setCursors(cursors.slice(0, -1))}
              >
                上一页
              </button>
              <span>
                第 {cursors.length + 1} 页 · 共 {data.entry_count} 条
              </span>
              <button
                type="button"
                className="btn btn-ghost btn-small"
                disabled={loading || !next}
                onClick={() => next && setCursors([...cursors, next])}
              >
                下一页
              </button>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}

function Addition({
  owner,
  username,
  period,
  close,
  success,
}: Props & { owner: string; period: string; success: (notice: string) => void }) {
  const { api } = usePortal()
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [uncertain, setUncertain] = useState(false)
  const lock = useRef(false)
  const key = useMutationKey()
  const credits = Number(amount)
  const valid =
    Number.isInteger(credits) &&
    credits > 0 &&
    credits <= 1000000 &&
    !!reason.trim() &&
    [...reason.trim()].length <= 500
  async function submit() {
    if (!api.gpuCredits || !valid || lock.current) return
    lock.current = true
    setBusy(true)
    const body = { period, credits, reason: reason.trim() }
    try {
      await api.gpuCredits.add(owner, { ...body, request_id: key([owner, body]) })
      success(period + ' 已追加 ' + credits + ' 分。')
    } catch (err) {
      if (err instanceof ApiError && err.details?.reason === 'month_changed')
        setError('月份已变更，请返回明细刷新。')
      else if (!(err instanceof ApiError) || err.uncertainWrite || err.retryable) {
        setUncertain(true)
        setError('尚未确认追加结果。可重试原请求，或返回核对本月额度。')
      } else setError('未能追加，请核对账号、积分和原因。')
    } finally {
      setBusy(false)
      lock.current = false
    }
  }
  const back = () => {
    if (!lock.current) {
      close()
      if (uncertain || error) refreshPortalData()
    }
  }
  return (
    <Modal
      title={'为 @' + username + ' 追加模拟积分'}
      onClose={back}
      dismissDisabled={busy}
      description={'仅 ' + period + ' 有效，不改变 GPU 权限和下月额度。'}
      footer={
        <>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={back}>
            返回明细
          </button>
          <button type="button" className="btn btn-primary" disabled={busy || !valid} onClick={submit}>
            {busy ? '正在提交…' : uncertain ? '重试追加' : '确认追加'}
          </button>
        </>
      }
    >
      <Field label="追加积分">
        <input
          type="number"
          min="1"
          max="1000000"
          step="1"
          value={amount}
          disabled={busy || uncertain}
          onChange={(e) => setAmount(e.target.value)}
        />
      </Field>
      <Field label="追加原因" hint={[...reason.trim()].length > 500 ? '最多 500 个字符。' : undefined}>
        <input
          type="text"
          value={reason}
          disabled={busy || uncertain}
          onChange={(e) => setReason(e.target.value)}
        />
      </Field>
      {error && <Alert tone="warning">{error}</Alert>}
    </Modal>
  )
}
