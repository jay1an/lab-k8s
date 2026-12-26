import { createContext, useContext, useState } from 'react'
import type { Dispatch, ReactNode, SetStateAction } from 'react'
import type { ApplicationFields as Fields } from '../lib/requestInput'

type Drafts = Record<string, Fields>
const Context = createContext<[Drafts, Dispatch<SetStateAction<Drafts>>] | null>(null)

// Keep independent edits while switching pools and uses. The route and
// account bound the lifetime. No text is persisted in history or storage.
export function ApplicationDrafts({ children }: { children: ReactNode }) {
  const state = useState<Drafts>({})
  return <Context.Provider value={state}>{children}</Context.Provider>
}

export function useApplicationFields(key: string, initial: Fields) {
  const drafts = useContext(Context)
  if (!drafts) throw Error('Missing application drafts')
  const [values, set] = drafts
  function change(field: keyof Fields, value: string) {
    set((all) => ({ ...all, [key]: { ...(all[key] ?? initial), [field]: value } }))
  }
  return { fields: values[key] ?? initial, change, edited: !!values[key] }
}
