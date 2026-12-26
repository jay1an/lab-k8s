package store

import "context"

// Registration writes and graduation share the same lock for an account.
// No database transaction stays open across directory calls.
func MemberLock(username string) string { return "member:" + username }

// IdempotencyLock blocks concurrent requests with the same scoped key across
// processes. It uses a session advisory lock on a dedicated pooled connection;
// the callback must be called exactly once after the response is persisted.
func (s *PG) IdempotencyLock(ctx context.Context, key string) (func(), error) {
	conn, err := s.pool.Acquire(ctx)
	if err != nil {
		return nil, err
	}
	if _, err := conn.Exec(ctx, `SELECT pg_advisory_lock(hashtextextended($1, 0))`, key); err != nil {
		conn.Release()
		return nil, err
	}
	var once bool
	return func() {
		if once {
			return
		}
		once = true
		_, _ = conn.Exec(context.Background(), `SELECT pg_advisory_unlock(hashtextextended($1, 0))`, key)
		conn.Release()
	}, nil
}
