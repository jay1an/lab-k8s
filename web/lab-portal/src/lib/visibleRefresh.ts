import type { Me } from '../api/types'
import { awaitingFirstHome } from './pool_access'

export function setupStage(me: Me | null) {
  if (me?.home?.status === 'PROVISIONING') return 'disk'
  if (me?.home?.status === 'NOT_CONFIGURED' && awaitingFirstHome(me)) return 'enrollment'
  return null
}

// Only the first few minutes need fast updates. A forgotten tab should then
// cost no more than the ordinary account summary.
export function setupInterval(stage: NonNullable<ReturnType<typeof setupStage>>, attempts: number) {
  if (stage === 'enrollment') return attempts < 12 ? 10_000 : 60_000
  return attempts < 60 ? 5_000 : 60_000
}

// Callers handle response errors and session invalidation. Schedule after the
// request settles so slow reads and focus events cannot race the next update.
export function pollVisible(refresh: () => Promise<void> | void, delay: (attempts: number) => number) {
  let timer: number | undefined
  let attempts = 0
  let lastRead = Number.NEGATIVE_INFINITY
  let pending = false
  let disposed = false

  function stop() {
    window.clearTimeout(timer)
    timer = undefined
  }
  function schedule() {
    if (disposed || pending || timer !== undefined || document.visibilityState !== 'visible') return
    timer = window.setTimeout(read, delay(attempts))
  }
  async function read() {
    stop()
    if (disposed || pending || document.visibilityState !== 'visible') return
    pending = true
    attempts++
    try {
      await refresh()
    } finally {
      pending = false
      lastRead = Date.now()
      schedule()
    }
  }
  function resume() {
    if (document.visibilityState !== 'visible') return stop()
    if (Date.now() - lastRead >= 5_000) void read()
    else schedule()
  }

  schedule()
  document.addEventListener('visibilitychange', resume)
  window.addEventListener('focus', resume)
  return () => {
    disposed = true
    stop()
    document.removeEventListener('visibilitychange', resume)
    window.removeEventListener('focus', resume)
  }
}
