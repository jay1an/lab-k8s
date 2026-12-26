import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const portal = vi.hoisted(() => ({
  value: {
    me: null as unknown,
    loading: false,
    error: null as unknown,
    sessionExpired: false,
    reload: vi.fn(),
  },
}))

vi.mock('../portal/PortalProvider', () => ({
  usePortal: () => portal.value,
}))

import { SignedOutPage } from '../pages/SignedOutPage'

function renderSignedOut(search = '') {
  return render(
    <MemoryRouter initialEntries={[`/signed-out${search}`]}>
      <SignedOutPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  sessionStorage.clear()
  portal.value = { me: null, loading: false, error: null, sessionExpired: false, reload: vi.fn() }
})

describe('退出页只依据当前实际会话状态', () => {
  it('有效会话不显示已退出', () => {
    portal.value.me = { subject: { username: 'member' } }
    portal.value.sessionExpired = false
    renderSignedOut()
    expect(screen.getByText('当前仍处于登录状态')).toBeInTheDocument()
    expect(screen.queryByText('已退出登录')).not.toBeInTheDocument()
  })

  it.each(['loading', 'still logged in', 'offline'])('身份确认前保留本次退出标记 %s', (mode) => {
    sessionStorage.setItem('lab-portal.logout', 'pending')
    sessionStorage.setItem('lab-portal.logout.state', 'state-1')
    if (mode === 'loading') portal.value.loading = true
    if (mode === 'still logged in') portal.value.me = { subject: { username: 'member' } }
    if (mode === 'offline') portal.value.error = { status: 503 }
    renderSignedOut('?state=state-1')
    expect(sessionStorage.getItem('lab-portal.logout')).toBe('pending')
    expect(sessionStorage.getItem('lab-portal.logout.state')).toBe('state-1')
    expect(screen.queryByText('已退出登录')).not.toBeInTheDocument()
  })

  it('确认 401 且本次回跳 state 匹配才显示已退出', () => {
    sessionStorage.setItem('lab-portal.logout', 'pending')
    sessionStorage.setItem('lab-portal.logout.state', 'state-1')
    portal.value.error = { status: 401 }
    portal.value.sessionExpired = true
    renderSignedOut('?state=state-1')
    expect(screen.getByText('已退出登录')).toBeInTheDocument()
    expect(sessionStorage.getItem('lab-portal.logout')).toBe('complete')
  })

  it('确认 401 + 旧 complete 标记在正常刷新后保持已退出', () => {
    sessionStorage.setItem('lab-portal.logout', 'complete')
    portal.value.error = { status: 401 }
    portal.value.sessionExpired = true
    renderSignedOut()
    expect(screen.getByText('已退出登录')).toBeInTheDocument()
  })

  it('503 时旧 complete 标记不能冒充已退出', () => {
    sessionStorage.setItem('lab-portal.logout', 'complete')
    portal.value.error = { status: 503 }
    portal.value.sessionExpired = false
    renderSignedOut()
    expect(screen.getByText('无法确认当前登录状态')).toBeInTheDocument()
    expect(screen.queryByText('已退出登录')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(portal.value.reload).toHaveBeenCalled()
  })

  it('断网/未知错误同样失败关闭', () => {
    sessionStorage.setItem('lab-portal.logout', 'complete')
    portal.value.error = new TypeError('Failed to fetch')
    renderSignedOut()
    expect(screen.getByText('无法确认当前登录状态')).toBeInTheDocument()
    expect(screen.queryByText('已退出登录')).not.toBeInTheDocument()
  })

  it('401 但没有本次退出标记时显示未确认而非已退出', () => {
    portal.value.error = { status: 401 }
    portal.value.sessionExpired = true
    renderSignedOut()
    expect(screen.getByText('当前未登录')).toBeInTheDocument()
    expect(screen.queryByText('已退出登录')).not.toBeInTheDocument()
  })
})
