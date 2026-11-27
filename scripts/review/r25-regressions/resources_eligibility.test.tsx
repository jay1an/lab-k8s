import { render, screen, within } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'

vi.mock('../api/resources-fixtures', async (original) => {
  const actual = await original<typeof import('../api/resources-fixtures')>()
  return {
    ...actual,
    resourceSnapshot: (...args: Parameters<typeof actual.resourceSnapshot>) => {
      const snapshot = actual.resourceSnapshot(...args)
      snapshot.nodes = snapshot.nodes.map((node) =>
        node.name === 'compute-demo-01' ? { ...node, workspace_eligible: false } : node)
      return snapshot
    },
  }
})

beforeEach(() => {
  clearPreviewMode()
  window.sessionStorage.clear()
})

it('keeps an explicit ineligible state on a compute node', async () => {
  window.history.replaceState(null, '', '/lab/resources?mode=fixture&persona=basic&scenario=fresh')
  render(<App />)
  const title = await screen.findByText('compute-demo-01')
  const node = title.closest('.node-card') as HTMLElement
  expect(within(node).getByText(/不接收普通工作区/)).toBeInTheDocument()
})
