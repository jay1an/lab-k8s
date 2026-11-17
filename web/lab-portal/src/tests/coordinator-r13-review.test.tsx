import { act, cleanup, fireEvent, render, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import observed from '../fixtures/r13-observed-state.json'

const state = vi.hoisted(() => ({ api: null as any }))
vi.mock('../api', async () => {
  const actual = await vi.importActual<typeof import('../api')>('../api')
  return {
    ...actual,
    createPortalApi: vi.fn(async () => state.api),
    readPortalEnv: () => ({ mode: 'live', persona: null, scenario: 'fresh' }),
  }
})
import App from '../App'
import { refreshPortalData } from '../lib/refresh'

const member = observed.admin_users.find(u => u.subject.username === 'r8-member')!
const admin = observed.admin_users.find(u => u.subject.username === 'r8-admin')!
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: 'qa-only', pools: [], grants: [] }

beforeEach(() => {
  window.history.replaceState({}, '', import.meta.env.BASE_URL + 'admin/users/' + member.subject.coder_user_id)
})
afterEach(() => cleanup())

describe('real App refresh preserves an unsaved editor', () => {
  it('keeps the member form mounted while refreshing me', async () => {
    let resolveNext!: (v: typeof me) => void
    const pending = new Promise<typeof me>(resolve => { resolveNext = resolve })
    const getMe = vi.fn().mockResolvedValueOnce(me).mockImplementationOnce(() => pending)
    state.api = {
      getMe, setCsrfToken: vi.fn(), adminGetUser: vi.fn(async () => member),
      getMeta: vi.fn(async () => ({ service: 'lab-policy', contract_version: '1.1.0', policy_version: 'test' })),
    }
    const view = render(<App />)
    try {
      await waitFor(() => expect(document.querySelector('input[maxlength="500"]')).not.toBeNull())
      const editor = document.querySelector('input[maxlength="500"]') as HTMLInputElement
      fireEvent.change(editor, { target: { value: 'keep this unsaved reason' } })
      act(() => refreshPortalData())
      await waitFor(() => expect(getMe).toHaveBeenCalledTimes(2))
      expect(document.querySelector('input[maxlength="500"]'), 'refresh must not unmount the editor').toBe(editor)
      expect(editor.value).toBe('keep this unsaved reason')
      await act(async () => { resolveNext(me); await pending })
      await waitFor(() => expect(document.querySelector('input[maxlength="500"]')).toBe(editor))
      expect(editor.value).toBe('keep this unsaved reason')
    } finally {
      await act(async () => { resolveNext(me); await pending })
      view.unmount()
    }
  })
})
