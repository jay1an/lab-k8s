import type { ComponentProps } from 'react'
import { MemoryRouter as Router } from 'react-router-dom'
import { routerOptions } from '../lib/router'

export function MemoryRouter(props: Omit<ComponentProps<typeof Router>, 'future'>) {
  return <Router {...props} future={routerOptions} />
}
