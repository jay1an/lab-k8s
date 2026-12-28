import { createContext, useCallback, useContext, useEffect, useReducer, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { canCancelJob, isRunningJob, lostTrainingAccess, trainingID, trainingStatus } from '../api/training'
import type { TrainingJob } from '../api/training'
import { refreshPortalData } from '../lib/refresh'
import { usePortal } from './PortalProvider'

// At most one task can be in flight. Do not retain commands, paths or log
// lines in the shell, a desktop notification, or browser storage.
type Summary = Pick<TrainingJob, 'id' | 'status' | 'updated_at' | 'created_at'>
type Progress = { last?: Summary; finished?: Summary }
type Action = { job: Summary } | 'dismiss' | { forget: string | undefined }

function advance(state: Progress, action: Action): Progress {
  if (action === 'dismiss') return { last: state.last }
  if ('forget' in action) {
    return action.forget && action.forget !== state.last?.id ? state : {}
  }
  const { job } = action
  const last = state.last
  if (!trainingID.test(job.id) || !Object.hasOwn(trainingStatus, job.status)) return state
  if (last?.id === job.id) {
    if (!isRunningJob(last) || (last.status === 'stopping' && canCancelJob(job))) return state
    if (isRunningJob(job) && Date.parse(last.updated_at) > Date.parse(job.updated_at)) return state
    if (!isRunningJob(job)) return { last: job, finished: job }
    if (last.updated_at === job.updated_at && last.status === job.status) return state
  } else if (!isRunningJob(job) || (last && Date.parse(last.created_at) > Date.parse(job.created_at))) {
    // Merely opening history or a completed run must never trigger an alert.
    return state
  }
  return { last: job }
}

interface Activity {
  running?: Summary
  finished?: Summary
  desktop?: string
  subscribe: (id: string | undefined) => void
  observe: (job: Summary) => void
  dismiss: () => void
  forget: (id?: string) => void
}

const Context = createContext<Activity>({ subscribe() {}, observe() {}, dismiss() {}, forget() {} })

export function useTrainingProgress() {
  return useContext(Context)
}

export function useTrackJob(job?: TrainingJob | null, error?: unknown, id?: string) {
  const { observe, forget } = useTrainingProgress()
  useEffect(() => {
    if (lostTrainingAccess(error)) forget(error.status === 404 ? id : undefined)
    else if (!error && job) observe(job)
  }, [observe, forget, job, error, id])
}

export function TrainingProgress({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const { api } = usePortal()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [{ last, finished }, dispatch] = useReducer(advance, {})
  const [desktop, subscribe] = useState<string>()
  const desktopAlert = useRef<Notification>()
  const sent = useRef<string>()
  const running = enabled && last && isRunningJob(last) ? last : undefined
  const observe = useCallback(
    ({ id, created_at, updated_at, status }: Summary) => {
      if (enabled) dispatch({ job: { id, created_at, updated_at, status } })
    },
    [enabled],
  )
  const dismiss = useCallback(() => dispatch('dismiss'), [])

  const forget = useCallback((id?: string) => {
    dispatch({ forget: id })
    subscribe((current) => (id && current !== id ? current : undefined))
    if (!id || sent.current === id) desktopAlert.current?.close()
  }, [])

  useEffect(() => {
    if (!enabled) forget()
    return () => desktopAlert.current?.close()
  }, [enabled, forget])

  const id = running?.id
  useEffect(() => {
    if (!id || !api.listTrainingJobs) return
    // Overview, task list, compose form and the active detail already refresh.
    // Other pages only poll while a task is known to be active.
    const watched = ['/', '/training', '/training/new', '/training/' + id].includes(pathname)
    let live = true,
      busy = false
    async function tick() {
      if (busy || (document.hidden ? desktop !== id : watched)) return
      busy = true
      try {
        const result = await api.listTrainingJobs!({ limit: 2 })
        if (!live) return
        const row = result.items.find((job) => job.id === id) ?? (await api.getTrainingJob!(id!))
        if (live && row.id === id) observe(row)
      } catch (error) {
        if (live && lostTrainingAccess(error)) forget(error.status === 404 ? id : undefined)
      } finally {
        busy = false
      }
    }
    const timer = window.setInterval(tick, 12_000)
    document.addEventListener('visibilitychange', tick)
    return () => {
      live = false
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [id, api, observe, forget, pathname, desktop])

  useEffect(() => {
    if (!enabled || !finished) return
    const path = '/training/' + finished.id
    if (sent.current !== finished.id) {
      sent.current = finished.id
      refreshPortalData()
      if (desktop === finished.id) {
        subscribe(undefined)
        try {
          if (Notification.permission === 'granted') {
            desktopAlert.current?.close()
            const alert = new Notification('GPU 任务' + trainingStatus[finished.status], {
              tag: 'lab-task-' + finished.id,
            })
            desktopAlert.current = alert
            alert.onclick = () => {
              alert.close()
              window.focus()
              navigate(path)
            }
          }
        } catch {
          /* Some mobile browsers only support in-page notifications. */
        }
      }
    }
    if (pathname === path) dismiss()
  }, [desktop, dismiss, enabled, finished, navigate, pathname])

  return (
    <Context.Provider
      value={{
        running,
        finished: enabled ? finished : undefined,
        desktop,
        subscribe,
        observe,
        dismiss,
        forget,
      }}
    >
      {children}
    </Context.Provider>
  )
}
