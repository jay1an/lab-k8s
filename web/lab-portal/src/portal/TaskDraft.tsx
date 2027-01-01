import { createContext, useContext, useLayoutEffect, useState } from 'react'
import type { Dispatch, ReactNode, SetStateAction } from 'react'
import { useLocation } from 'react-router-dom'
import { exampleDraft, type TrainingDraft } from '../lib/trainingInput'

interface Attempt {
  payload: string
  key: string
  pending: boolean
}

interface Project {
  origin: string
  fields: TrainingDraft
  attempt?: Attempt
}

interface Tab {
  project?: Project
  continuation?: Project
  example?: Attempt & { cards: number }
}

interface Buffer {
  saved: Tab
  set: Dispatch<SetStateAction<Tab>>
}

// Mounted inside the owner-keyed portal. Never persist paths or commands to
// browser storage. A recipe has its own retry key and no personal fields.
const Context = createContext<Buffer | null>(null)
const empty: Tab = {}

export function TaskDraft({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [saved, set] = useState<Tab>(empty)
  useLayoutEffect(() => {
    if (!enabled) set(empty)
  }, [enabled])
  return <Context.Provider value={{ saved: enabled ? saved : empty, set }}>{children}</Context.Provider>
}

function useBuffer() {
  const value = useContext(Context)
  if (!value) throw Error('TaskDraft provider missing')
  return value
}

export function useHasTaskDraft() {
  return !!useBuffer().saved.project
}

function submitting(tab: Tab) {
  return !!(tab.project?.attempt?.pending || tab.continuation?.attempt?.pending || tab.example?.pending)
}

function settle(tab: Tab, key: string, accepted: boolean): Tab {
  const { example } = tab
  if (example?.key === key) {
    return { ...tab, example: accepted ? undefined : { ...example, pending: false } }
  }
  for (const slot of ['project', 'continuation'] as const) {
    const project = tab[slot]
    if (project?.attempt?.key === key) {
      const retry = { ...project, attempt: { ...project.attempt, pending: false } }
      return { ...tab, [slot]: accepted ? undefined : retry }
    }
  }
  return tab
}

export function useTaskDraft(initial: TrainingDraft, restoreDraft: boolean, source?: string) {
  const { saved, set } = useBuffer()
  // Terminal links and "run again" own their navigation entry until edited.
  // A guide link opens the requested example even when a project is saved.
  const { key } = useLocation()
  // A continuation cannot overwrite or leak into a fresh project draft.
  const slot = source ? 'continuation' : 'project'
  const origin = source ?? key
  const belongs = (project?: Project) => restoreDraft || project?.origin === origin ? project : undefined
  const active = belongs(saved[slot])
  const [cards, setCards] = useState(() =>
    initial.example ?? (restoreDraft && saved.example?.pending ? saved.example.cards : undefined),
  )
  const project = active?.fields ?? { ...initial, entryBound: !!initial.project.trim(), example: undefined }
  const draft = cards ? exampleDraft(cards) : project
  const pending = submitting(saved)

  function change(patch: Partial<TrainingDraft>) {
    if (pending) return
    const { example, ...fields } = patch
    if ('example' in patch) setCards(example)
    if (!Object.keys(fields).length) return
    // A picker response can arrive after a CPU or duration edit. Merge into
    // the latest project, leaving the example and any retry keys untouched.
    set(current => {
      if (submitting(current)) return current
      const edit = belongs(current[slot])
      return {
        ...current,
        [slot]: { origin, fields: { ...(edit?.fields ?? project), ...fields }, attempt: edit?.attempt },
      }
    })
  }

  function start(payload: string) {
    const prior = cards ? saved.example : active?.attempt
    const key = prior?.payload === payload ? prior.key : crypto.randomUUID()
    const attempt = { key, payload, pending: true }
    set(current => cards
      ? { ...current, example: { ...attempt, cards } }
      : { ...current, [slot]: { origin, fields: project, attempt } })
    return key
  }

  function finish(key: string, accepted: boolean) {
    set(current => settle(current, key, accepted))
  }

  function discard() {
    set(current => {
      if (submitting(current)) return current
      if (cards) return { ...current, example: undefined }
      return belongs(current[slot]) ? { ...current, [slot]: undefined } : current
    })
  }
  return { draft, resumed: !!active, pending, change, start, finish, discard }
}
