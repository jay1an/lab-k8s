package testdb

import (
	"context"
	"fmt"
	"time"

	"github.com/jackc/pgx/v5"
)

// WaitForBlocked reports when another transaction is waiting behind tx.
// Call with a deadline so a missed synchronization point fails the test.
func WaitForBlocked(ctx context.Context, tx pgx.Tx) error {
	return WaitForWaiters(ctx, tx, 1)
}

// WaitForWaiters counts direct and indirect waiters, scoped to this
// transaction. An unrelated test locking the same table cannot satisfy it.
func WaitForWaiters(ctx context.Context, tx pgx.Tx, n int) error {
	if _, ok := ctx.Deadline(); !ok {
		return fmt.Errorf("a lock barrier requires a deadline")
	}
	for {
		var blocked int
		err := tx.QueryRow(ctx, `WITH RECURSIVE waiting(pid) AS (
			SELECT pg_backend_pid()
			UNION
			SELECT l.pid FROM pg_locks l JOIN waiting w ON w.pid = ANY(pg_blocking_pids(l.pid))
			WHERE NOT l.granted
		) SELECT count(*)-1 FROM waiting`).Scan(&blocked)
		if err != nil {
			return fmt.Errorf("wait for blocked transaction: %w", err)
		}
		if blocked >= n {
			return nil
		}
		time.Sleep(time.Millisecond)
	}
}
