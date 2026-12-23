import { useEffect } from 'react'

export function useVisiblePoll(reload: () => void, delay: number, loading: boolean) {
  useEffect(() => {
    if (!delay || loading) return
    const tick = () => { if (document.visibilityState !== 'hidden') reload() }
    const timer = window.setInterval(tick, delay)
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [reload, delay, loading])
}
