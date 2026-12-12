import { render, screen, within } from '@testing-library/react'
import { beforeEach, it, expect } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'

beforeEach(() => {
  clearPreviewMode()
  window.sessionStorage.clear()
})

for (const persona of ['basic', 'onboarding']) {
  for (const [path, title] of [['/', 'CPU 池'], ['/requests/new', 'CPU 工作区']]) {
    it(`CPU creation for ${persona} on ${path}`, async () => {
      window.history.replaceState(null, '', `/lab${path}?mode=fixture&persona=${persona}`)
      render(<App />)
      const cpu = await screen.findByRole('heading', { name: title })
      const card = within(cpu.closest('article')!)
      const link = card.queryByRole('link', { name: '创建工作区' })
      if (persona === 'basic') {
        expect(link).toHaveAttribute('href', '/templates')
      } else {
        if (path === '/') expect(screen.getByText('工作区启动被阻止')).toBeInTheDocument()
        expect(link).toBeNull()
      }
    })
  }
}
