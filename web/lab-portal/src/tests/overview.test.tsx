import { render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'

function enter(url: string) {
  window.history.replaceState(null, '', url)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('overview in fixture mode', () => {
  it('marks the preview and shows the member tier without admin navigation', async () => {
    enter('/lab/?mode=fixture&persona=basic')
    render(<App />)

    expect((await screen.findAllByText('Demo basic')).length).toBeGreaterThan(0)
    expect(screen.getByText(/Preview mode — synthetic data/)).toBeInTheDocument()
    expect(screen.getAllByText('Basic Member').length).toBeGreaterThan(0)
    expect(screen.getByText('Premium GPU Pool')).toBeInTheDocument()
    expect(screen.getByText('Not open')).toBeInTheDocument()
    expect(screen.queryByText('Platform Admin')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Approvals' })).not.toBeInTheDocument()
  })

  it('shows Home as not configured and blocks the launch message', async () => {
    enter('/lab/?mode=fixture&persona=onboarding')
    render(<App />)

    expect(await screen.findByText('Workspace launch is blocked')).toBeInTheDocument()
    const home = screen.getByText('Persistent Home').closest('.home-card') as HTMLElement
    expect(within(home).getAllByText('Not configured').length).toBeGreaterThan(0)
    expect(within(home).queryByText('Ready')).not.toBeInTheDocument()
  })

  it('exposes admin navigation only for a Platform Admin', async () => {
    enter('/lab/?mode=fixture&persona=admin')
    render(<App />)

    expect(await screen.findByRole('link', { name: 'Approvals' })).toBeInTheDocument()
    expect(screen.getAllByText('Platform Admin').length).toBeGreaterThan(0)
  })
})

describe('live mode failure handling', () => {
  it('shows an API error and never falls back to synthetic data', async () => {
    enter('/lab/')
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    )
    render(<App />)

    expect(await screen.findByText('Lab API is unreachable')).toBeInTheDocument()
    expect(screen.queryByText('Demo basic')).not.toBeInTheDocument()
    expect(screen.queryByText(/Preview mode/)).not.toBeInTheDocument()
  })
})
