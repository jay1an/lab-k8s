// Package testdb creates a private PostgreSQL schema per test fixture. Every
// Open starts from the real migrations, including their seed data. Tests that
// need to reconnect to the same data explicitly use DSN on that fixture.
package testdb

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/store"
)

func schemaDSN(base, name string) string {
	if !strings.HasPrefix(base, "postgres://") && !strings.HasPrefix(base, "postgresql://") {
		return base + " search_path=" + name
	}
	sep := "?"
	if strings.Contains(base, "?") {
		sep = "&"
	}
	return base + sep + "search_path=" + name
}

// EmptyDSN creates a private schema without bootstrapping the tables. This
// lets command tests detect accidental schema changes even on failed starts.
// The schema is removed after the test, after any attached connections close.
func EmptyDSN(t *testing.T) string {
	t.Helper()
	base := os.Getenv("LAB_POLICY_TEST_DSN")
	if base == "" {
		t.Skip("LAB_POLICY_TEST_DSN not set; skipping PostgreSQL integration test")
	}
	var suffix [12]byte
	rand.Read(suffix[:])
	name := "t_" + hex.EncodeToString(suffix[:])
	dsn := schemaDSN(base, name)
	cfg, err := pgx.ParseConfig(dsn)
	if err != nil || cfg.RuntimeParams["search_path"] != name {
		t.Fatal("cannot isolate the test schema")
	}
	ctx, cancel := context.WithTimeout(t.Context(), 45*time.Second)
	defer cancel()
	conn, err := pgx.Connect(ctx, base)
	if err != nil {
		t.Fatalf("connect to scratch PostgreSQL: %v", err)
	}
	defer conn.Close(context.Background())
	schema := pgx.Identifier{name}.Sanitize()
	if _, err := conn.Exec(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatalf("create test schema: %v", err)
	}
	t.Cleanup(func() {
		// t.Context is already cancelled during cleanup. This callback
		// owns only the random schema created successfully above.
		ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		conn, err := pgx.Connect(ctx, base)
		if err != nil {
			t.Errorf("reconnect to scratch PostgreSQL: %v", err)
			return
		}
		defer conn.Close(ctx)
		if _, err := conn.Exec(ctx, "DROP SCHEMA "+schema+" CASCADE"); err != nil {
			t.Errorf("remove test schema: %v", err)
		}
	})
	return dsn
}

// Open applies the real migrations to a fresh schema and skips tests if
// no scratch PostgreSQL has been configured.
func Open(t *testing.T) *store.PG {
	t.Helper()
	dsn := EmptyDSN(t)
	ctx, cancel := context.WithTimeout(t.Context(), 45*time.Second)
	defer cancel()
	st, err := store.Open(ctx, dsn)
	if err != nil {
		t.Fatalf("open store: %v", err)
	}
	t.Cleanup(st.Close)
	return st
}

// DSN preserves the fixture's search path for CLI and restart tests.
func DSN(st *store.PG) string { return st.Pool().Config().ConnString() }
