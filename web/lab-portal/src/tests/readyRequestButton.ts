import { screen, waitFor } from '@testing-library/react'

// Workspace requests allow editing while the check for an existing request is still in progress.
export function readyRequestButton() {
  return waitFor(() => {
    const button = screen.getByRole('button', { name: '提交申请' })
    expect(button).toBeEnabled()
    return button
  })
}
