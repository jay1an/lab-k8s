import { useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { CreditOverview } from '../../api/credits'
import { cardTime, cohortUsage, isStudent } from '../../lib/adminGPU'
import { points, shiftMonth } from '../../lib/gpuCredits'
import { LAB_TIME_ZONE } from '../../i18n/zh'
import { GPUCreditRoster } from './GPUCreditRoster'
import '../../components/credits.css'

const dateInLab = new Intl.DateTimeFormat('sv-SE', {
  timeZone: LAB_TIME_ZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})
const dateText = new Intl.DateTimeFormat('zh-CN', { timeZone: LAB_TIME_ZONE, month: 'long', day: 'numeric' })

type PeriodProps = { statement: CreditOverview; change: (period?: string) => void; loading: boolean }

function MonthSwitcher({ statement: v, change, loading }: PeriodProps) {
  const [year, month] = v.period.split('-')
  const current = v.period === v.current_period
  const start = dateInLab.format(new Date(v.tracking_since)).slice(0, 7)
  return (
    <div className="gpu-switcher">
      {!current && (
        <button className="btn btn-ghost btn-small" type="button" onClick={() => change()} disabled={loading}>
          回到本月
        </button>
      )}
      <button
        className="btn btn-ghost icon-button"
        type="button"
        aria-label="上月"
        onClick={() => change(shiftMonth(v.period, -1))}
        disabled={loading || v.period <= start}
      >
        <ChevronLeft aria-hidden />
      </button>
      <strong>
        {year} 年 {Number(month)} 月
      </strong>
      <button
        className="btn btn-ghost icon-button"
        type="button"
        aria-label="下月"
        disabled={loading || current}
        onClick={() => {
          const next = shiftMonth(v.period, 1)
          change(next === v.current_period ? undefined : next)
        }}
      >
        <ChevronRight aria-hidden />
      </button>
    </div>
  )
}

export function GPUCreditsPanel(props: PeriodProps) {
  const { statement: v } = props
  const [students, setStudents] = useState(false)
  const [skipTest, setSkipTest] = useState(false)
  const members = v.items.filter((r) => (!students || isStudent(r)) && (!skipTest || !r.verification))
  const totals = cohortUsage(members)
  const seconds = totals.workspaces + totals.training
  const startDate = new Date(v.tracking_since)
  return (
    <section className="desk-panel gpu-month" aria-labelledby="gpu-credit-title">
      <header>
        <h2 id="gpu-credit-title">
          月度积分 <span>模拟记账</span>
        </h2>
        <MonthSwitcher {...props} />
      </header>
      <div className="gpu-month-scope">
        <div role="group" aria-label="统计范围">
          <button type="button" aria-pressed={!students} onClick={() => setStudents(false)}>
            全部账号
          </button>
          <button type="button" aria-pressed={students} onClick={() => setStudents(true)}>
            仅学生
          </button>
        </div>
        {v.items.some((r) => r.verification) && (
          <label>
            <input type="checkbox" checked={skipTest} onChange={(e) => setSkipTest(e.target.checked)} />
            排除验收账号
          </label>
        )}
        {dateInLab.format(startDate).startsWith(v.period) && (
          <small>{dateText.format(startDate)}起记账</small>
        )}
      </div>
      <div className="gpu-month-summary">
        <div className="gpu-month-total">
          <b>{points(totals.used)} 分</b>
          <span>
            {totals.active} / {members.length} 人用卡
          </span>
          <span className={totals.over ? 'gpu-over' : ''}>{totals.over} 人超额</span>
          {totals.held > 0 && <span>预留 {points(totals.held)} 分</span>}
          {totals.review > 0 && <span className="gpu-uncertain">{totals.review} 笔待核对</span>}
        </div>
        <div className="gpu-split">
          <div>
            <span>独立训练 {cardTime(totals.training)}</span>
            <span>工作区 {cardTime(totals.workspaces)}</span>
          </div>
          <div className="gpu-track" aria-hidden>
            {seconds > 0 && (
              <>
                <i style={{ width: (totals.training / seconds) * 100 + '%' }} />
                <i style={{ width: (totals.workspaces / seconds) * 100 + '%' }} />
              </>
            )}
          </div>
        </div>
      </div>
      <GPUCreditRoster period={v.period} members={members} pending={v.pending_students} />
    </section>
  )
}
