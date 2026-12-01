import { readFileSync } from 'node:fs'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { HomeCard } from '../components/HomeCard'
import type { Home } from '../api/types'
import { formatBytes } from '../lib/format'

const evidence = JSON.parse(readFileSync(process.env.R30K_LIVE_OBSERVATIONS!, 'utf8')) as {
  verified: boolean
  owners: { username: string; home: Home; summary_full_admin_equal: boolean }[]
}

describe('R30K HomeCard with the real authenticated /me.home responses', () => {
  for (const owner of evidence.owners) {
    it(`renders the observed usage and location for ${owner.username}`, () => {
      expect(evidence.verified && owner.summary_full_admin_equal).toBe(true)
      render(<HomeCard home={owner.home} limitBytes={owner.home.quota.hard_limit_bytes} />)
      for (const node of owner.home.storage_location!.nodes!) {
        expect(screen.getByText(`${node.name} · ${node.disk_path}`)).toBeInTheDocument()
      }
      if (owner.home.storage_location!.kind === 'nfs') {
        expect(screen.getByText(formatBytes(owner.home.quota.used_bytes))).toBeInTheDocument()
        expect(screen.getByText(/来源：内核项目配额/)).toBeInTheDocument()
      } else {
        expect(screen.getAllByText(formatBytes(owner.home.disk_usage!.used_bytes)).length).toBeGreaterThan(0)
        expect(screen.getByText(/上次用量采样.*非实时，已过期/)).toBeInTheDocument()
      }
    })
  }
})
