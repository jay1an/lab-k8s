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
	if _, ok := ctx.Deadline(); !ok {
		return fmt.Errorf("a lock barrier requires a deadline")
	}
	for {
		var blocked bool
		err := tx.QueryRow(ctx, `SELECT EXISTS (
			SELECT FROM pg_locks WHERE NOT granted AND pg_backend_pid()=ANY(pg_blocking_pids(pid))
		)`).Scan(&blocked)
		if err != nil {
			return fmt.Errorf("wait for blocked transaction: %w", err)
		}
		if blocked {
			return nil
		}
		time.Sleep(time.Millisecond)
	}
}
