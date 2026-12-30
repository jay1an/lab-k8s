import { useGPUCredits } from '../hooks/useGPUCredits'
import { balance, estimate } from '../lib/gpuCredits'

type Props = { models: string[]; count: number; minutes?: number }
export function CreditEstimate({ models, count, minutes }: Props) {
  const { data } = useGPUCredits()
  if (!data) return null
  const cost = estimate(data.points_per_hour, models, count, minutes)
  if (!cost) return null
  return (
    <p className="muted small">
      模拟积分 · {cost} · 本月{balance(data)}，不影响提交
    </p>
  )
}
