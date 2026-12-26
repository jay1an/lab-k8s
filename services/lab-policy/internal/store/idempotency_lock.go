package store

import (
	"context"
	"sync"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

// Registration writes and graduation share the same lock for an account.
// No database transaction stays open across directory calls.
func MemberLock(username string) string { return "member:" + username }

// IdempotencyLock serializes one scoped request across processes. Callers
// must defer release after success. A cancelled request cannot cancel its
// own cleanup or return a still-locked session to the pool.
func (s *PG) IdempotencyLock(ctx context.Context, key string) (func(), error) {
	conn, err := s.locks.Acquire(ctx)
	if err != nil {
		return nil, err
	}
	if _, err := conn.Exec(ctx, `SELECT pg_advisory_lock(hashtextextended($1, 0))`, key); err != nil {
		discardLockSession(conn)
		return nil, err
	}
	return sync.OnceFunc(func() {
		cleanup, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		defer cancel()
		var unlocked bool
		err := conn.QueryRow(cleanup, `SELECT pg_advisory_unlock(hashtextextended($1, 0))`, key).Scan(&unlocked)
		if err != nil || !unlocked {
			discardLockSession(conn)
			return
		}
		conn.Release()
	}), nil
}

// If PostgreSQL's answer was lost, session termination releases any lock
// it may still own. Detach first so no other request can reuse it.
func discardLockSession(conn *pgxpool.Conn) {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	_ = conn.Hijack().Close(ctx)
}
