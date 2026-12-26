package store

import (
	"context"
	"fmt"

	"lab.internal/lab-policy/migrations"
)

// Migrate applies every embedded migration whose version is not yet recorded.
// Each migration is transactional. The policy database is separate from Coder's and no
// Coder table is ever altered.
func (s *PG) Migrate(ctx context.Context) error {
	entries, err := migrations.FS.ReadDir(".")
	if err != nil {
		return fmt.Errorf("read migrations: %w", err)
	}
	// Advisory locks belong to one connection, not to a connection pool.
	conn, err := s.pool.Acquire(ctx)
	if err != nil {
		return err
	}
	defer conn.Release()
	// Serialize concurrent starts (and parallel test packages) on one database.
	var locked bool
	if err := conn.QueryRow(ctx, `SELECT pg_try_advisory_lock(721039471)`).Scan(&locked); err != nil {
		return err
	}
	if !locked {
		// Another process is migrating; wait for it, then re-check versions.
		if _, err := conn.Exec(ctx, `SELECT pg_advisory_lock(721039471)`); err != nil {
			return err
		}
	}
	defer func() { _, _ = conn.Exec(context.Background(), `SELECT pg_advisory_unlock(721039471)`) }()
	if _, err := conn.Exec(ctx, `CREATE TABLE IF NOT EXISTS schema_migrations (
		version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())`); err != nil {
		return err
	}
	for _, e := range entries {
		if e.IsDir() {
			continue
		}
		version := versionOf(e.Name())
		if version == 0 {
			continue
		}
		var applied bool
		if err := conn.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM schema_migrations WHERE version=$1)`, version).Scan(&applied); err != nil {
			return err
		}
		if applied {
			continue
		}
		body, err := migrations.FS.ReadFile(e.Name())
		if err != nil {
			return err
		}
		tx, err := conn.Begin(ctx)
		if err != nil {
			return err
		}
		if _, err := tx.Exec(ctx, string(body)); err != nil {
			tx.Rollback(ctx)
			return fmt.Errorf("migration %s: %w", e.Name(), err)
		}
		if _, err := tx.Exec(ctx, `INSERT INTO schema_migrations (version) VALUES ($1)`, version); err != nil {
			tx.Rollback(ctx)
			return err
		}
		if err := tx.Commit(ctx); err != nil {
			return err
		}
	}
	return nil
}

func versionOf(name string) int {
	var v int
	if _, err := fmt.Sscanf(name, "%04d", &v); err != nil {
		return 0
	}
	return v
}
