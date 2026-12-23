import { createContext, useContext, useLayoutEffect, useState } from 'react'
import type { MouseEvent } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import type { WorkspacePool } from '../lib/workspace_catalog'
import type { WorkspaceSelection } from '../lib/workspace_selection'
import { usePortal } from './PortalProvider'

interface Fields {
  pool: WorkspacePool
  name: string
  cpu: string
  memory: string
  typeId: string
  gpuCount: number
  stopHours: number
  selection: WorkspaceSelection
}

interface Draft {
  origin: string
  search: string
  fields: Fields
}

const Context = createContext<{
  draft: Draft | null
  save: (draft: Draft | null) => void
} | null>(null)

// Only the setup, quota and storage routes share this owner-keyed subtree.
// No form data is written to the URL, browser history or persistent storage.
export function WorkspaceDraftScope() {
  const [draft, save] = useState<Draft | null>(null)
  return <Context.Provider value={{ draft, save }}><Outlet /></Context.Provider>
}

export function useWorkspaceReturn() {
  const draft = useContext(Context)?.draft
  if (!draft) return null
  return {
    fields: draft.fields,
    link: {
      to: '/workspaces/new' + draft.search,
      state: { resumeWorkspace: draft.origin },
      replace: true,
    },
  }
}

export function useWorkspaceDraft() {
  const buffer = useContext(Context)
  const { key, search, state } = useLocation()
  const { reload } = usePortal()
  if (!buffer) throw Error('WorkspaceDraftScope missing')
  const { draft, save } = buffer
  // A new setup must start clean. Resume only via Back or our explicit return
  // link. Authorization, free hardware and the image catalogue are read anew.
  const [initial] = useState(() => draft && draft.search === search &&
    (draft.origin === key || draft.origin === state?.resumeWorkspace) ? draft.fields : null)
  useLayoutEffect(() => {
    save(null)
    if (initial) reload()
  }, [save, initial, reload])

  function remember(event: MouseEvent<HTMLAnchorElement>, fields: Fields) {
    if (event.defaultPrevented || event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    save({ origin: key, search, fields })
  }
  return { initial, remember }
}
