import { createContext, useContext, useLayoutEffect, useState } from 'react'
import type { Dispatch, ReactNode, SetStateAction } from 'react'
import { useLocation } from 'react-router-dom'
import type { TrainingDraft } from '../lib/trainingInput'

interface Attempt {
  payload: string
  key: string
}

interface Draft {
  origin: string
  fields: TrainingDraft
  attempt?: Attempt
  pending?: boolean
}

interface Buffer {
  saved: Draft | null
  set: Dispatch<SetStateAction<Draft | null>>
}

// This provider lives under the owner-keyed portal subtree. Only the current
// tab can resume an edit. Never serialize a project path or command on input.
const Context = createContext<Buffer | null>(null)

export function TaskDraft({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [saved, set] = useState<Draft | null>(null)
  useLayoutEffect(() => {
    if (!enabled) set(null)
  }, [enabled])
  return <Context.Provider value={{ saved: enabled ? saved : null, set }}>{children}</Context.Provider>
}

function useBuffer() {
  const value = useContext(Context)
  if (!value) throw Error('TaskDraft provider missing')
  return value
}

export function useHasTaskDraft() {
  return !!useBuffer().saved
}

export function useTaskDraft(initial: TrainingDraft, resume: boolean) {
  const { saved, set } = useBuffer()
  // A new terminal link or "run again" is explicit. Its parameters win
  // without replacing a previous edit until the user edits or submits.
  // Match the navigation entry, including the Back button. Do not close
  // over a stale editing flag when a picker completes in another window.
  const { key: origin } = useLocation()
  const belongs = (edit: Draft | null) => edit && (resume || edit.origin === origin) ? edit : null
  const active = belongs(saved)
  const draft = active?.fields ?? initial
  const pending = !!saved?.pending
  const change = (patch: Partial<TrainingDraft>) => {
    if (pending) return
    // A folder picker can return after the user changed CPU or duration.
    set(current => {
      if (current?.pending) return current
      const edit = belongs(current)
      return { origin, fields: { ...(edit?.fields ?? initial), ...patch }, attempt: edit?.attempt }
    })
  }
  const start = (payload: string) => {
    const prior = active?.attempt
    const key = prior && prior.payload === payload ? prior.key : crypto.randomUUID()
    set({ origin, fields: draft, pending: true, attempt: { key, payload } })
    return key
  }
  const finish = (key: string, accepted: boolean) => {
    set(current => {
      if (!current || current.attempt?.key !== key) return current
      return accepted ? null : { ...current, pending: false }
    })
  }
  const discard = () => { if (active && !pending) set(null) }
  return { draft, resumed: !!active, pending, change, start, finish, discard }
}
