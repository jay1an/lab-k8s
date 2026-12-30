import { useRef } from 'react'

// The same submission can be retried after a lost response. Never pair a
// previous idempotency key with changed inputs or a different resource.
export function useMutationKey() {
  const previous = useRef<{ body: string; key: string }>()
  return (payload: unknown) => {
    const body = JSON.stringify(payload)
    if (previous.current?.body !== body) previous.current = { body, key: crypto.randomUUID() }
    return previous.current.key
  }
}
