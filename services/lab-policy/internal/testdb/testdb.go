// Package testdb opens the scratch PostgreSQL used by integration tests.
// Each test process gets its own schema, so packages can run in parallel
// without truncating each other's rows.
package testdb

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"os"
	"strings"
	"sync"
	"testing"

	"github.com/jackc/pgx/v5/pgxpool"

	"lab.internal/lab-policy/internal/store"
)

var (
	once sync.Once
	dsn  string
	err  error
)

func schemaDSN(base string) (string, error) {
	ctx := context.Background()
	cfg, e := pgxpool.ParseConfig(base)
	if e != nil {
		return "", e
	}
	buf := make([]byte, 6)
	if _, e := rand.Read(buf); e != nil {
		return "", e
	}
	name := "t_" + hex.EncodeToString(buf)
	pool, e := pgxpool.NewWithConfig(ctx, cfg)
	if e != nil {
		return "", e
	}
	defer pool.Close()
	if _, e := pool.Exec(ctx, "CREATE SCHEMA "+name); e != nil {
		return "", e
	}
	sep := "?"
	if strings.Contains(base, "?") {
		sep = "&"
	}
	return base + sep + "search_path=" + name, nil
}

// Open returns a store bound to this process's schema, or skips the test.
func Open(t *testing.T) *store.PG {
	t.Helper()
	base := os.Getenv("LAB_POLICY_TEST_DSN")
	if base == "" {
		t.Skip("LAB_POLICY_TEST_DSN not set; skipping PostgreSQL integration test")
	}
	once.Do(func() { dsn, err = schemaDSN(base) })
	if err != nil {
		t.Fatalf("prepare test schema: %v", err)
	}
	st, e := store.Open(context.Background(), dsn)
	if e != nil {
		t.Fatalf("open store: %v", e)
	}
	t.Cleanup(st.Close)
	return st
}

// DSN returns the schema-scoped connection string, for reopening tests.
func DSN(t *testing.T) string {
	t.Helper()
	if dsn == "" {
		t.Skip("LAB_POLICY_TEST_DSN not set")
	}
	return dsn
}

// Truncate clears this schema so each test starts from an empty ledger.
func Truncate(t *testing.T, st *store.PG) {
	t.Helper()
	// A single commit also avoids repeatedly truncating the same dependent
	// tables via CASCADE, which is particularly slow on rotating disks.
	const reset = `TRUNCATE
		ssd_tasks, ssd_spaces, ssd_sync_settings, ssd_identities, ssd_backends,
		usage_reports, workspace_bindings, reservations, grants,
		access_requests, idempotency_keys, audit_events, homes, ledger, budgets,
		subjects, pool_templates, resource_pools
		CASCADE`
	if _, err := st.Pool().Exec(context.Background(), reset); err != nil {
		t.Fatalf("truncate test ledger: %v", err)
	}
}
