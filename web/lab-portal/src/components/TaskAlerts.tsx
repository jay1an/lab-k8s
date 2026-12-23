import { useState } from 'react'
import { Bell, BellRing, CheckCircle2, CircleAlert, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { trainingStatus } from '../api/training'
import { useTrainingProgress } from '../portal/TrainingProgress'

export function TaskBell({ id }: { id: string }) {
  const { desktop, subscribe } = useTrainingProgress()
  const [busy, setBusy] = useState(false)
  const [denied, setDenied] = useState(false)
  if (typeof Notification === 'undefined' || !Notification.requestPermission) return null
  const subscribed = desktop === id
  async function toggle() {
    if (subscribed) {
      subscribe(undefined)
      return
    }
    setBusy(true)
    try {
      const status = Notification.permission === 'default' ? await Notification.requestPermission() : Notification.permission
      if (status === 'granted') subscribe(id)
      else setDenied(true)
    } catch {
      setDenied(true)
    } finally {
      setBusy(false)
    }
  }
  if (denied) return <span className="small muted" role="status">浏览器未允许通知，仍可在门户查看进度。</span>
  return <button type="button" className="btn btn-ghost btn-small" aria-pressed={subscribed}
    title="本次任务结束时发送浏览器通知，请保留这个门户标签页" onClick={toggle} disabled={busy}>
    {subscribed ? <BellRing /> : <Bell />}{subscribed ? '已开提醒' : '结束时提醒我'}
  </button>
}

export function TaskActivity() {
  const { running } = useTrainingProgress()
  return running ? <span className="task-activity" aria-hidden="true">{trainingStatus[running.status]}</span> : null
}

export function TaskFinished() {
  const { finished, dismiss } = useTrainingProgress()
  if (!finished) return null
  const success = finished.status === 'succeeded'
  return <aside className="task-finished" role="status" aria-live="polite">
    {success ? <CheckCircle2 /> : <CircleAlert />}
    <span>GPU 任务{trainingStatus[finished.status]}</span>
    <Link to={'/training/' + finished.id} onClick={dismiss}>{success ? '查看结果' : '查看详情'}</Link>
    <button type="button" className="shell-icon" onClick={dismiss} aria-label="关闭任务提醒"><X /></button>
  </aside>
}
