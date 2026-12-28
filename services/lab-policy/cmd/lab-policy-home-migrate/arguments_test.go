package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5/pgconn"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func TestInvalidInputNeverOpensDatabase(t *testing.T) {
	owner := uuid.NewString()
	for _, args := range [][]string{
		{}, {"statsu", "--owner", owner}, {"status", "--owner", owner, "extra"},
		{"migrate", "--owner", uuid.Nil.String()}, {"abort", "--owner", owner, "--actor", uuid.Nil.String()},
		{"begin", "--owner", owner}, {"switch", "--owner", owner, "--target", "missing.json"},
		{"migrate", "--owner", owner, "--target", "ignored.json"},
	} {
		code, out := runCLI(t, "", args...)
		if code == 0 || strings.Contains(out, "panic:") || strings.Contains(out, "LAB_POLICY_DATABASE_URL") {
			t.Errorf("arguments %q unexpectedly reached database configuration or panicked: %d %s", args, code, out)
		}
	}
	for _, args := range [][]string{{"--help"}, {"status", "-h"}} {
		code, out := runCLI(t, "", args...)
		if code != 0 || !strings.Contains(out, "usage:") {
			t.Errorf("help %q: %d %s", args, code, out)
		}
	}
}

func targetFor(t *testing.T, owner uuid.UUID) (string, []byte) {
	t.Helper()
	target := store.HomeMigrationTarget{Claim: model.HomeClaim(owner), Volume: "lab-home-" + owner.String(),
		StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", DesiredBytes: 100 << 30}
	raw, err := json.Marshal(target)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "target.json")
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	return path, raw
}

func TestOnlyCurrentOwnerAndSingleTarget(t *testing.T) {
	owner := uuid.New()
	file, raw := targetFor(t, owner)
	check := func(id uuid.UUID) error {
		_, err := parse([]string{"switch", "--owner", id.String(), "--target", file})
		return err
	}
	if err := check(owner); err != nil {
		t.Fatal(err)
	}
	if check(uuid.New()) == nil {
		t.Fatal("accepted another owner's claim")
	}
	for _, data := range []string{string(raw) + " {}", string(raw[:len(raw)-1]) + ",\"unknown\":true}", "null"} {
		if err := os.WriteFile(file, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
		if check(owner) == nil {
			t.Fatal("accepted invalid target")
		}
	}
}

func TestOnlyExplicitMigrationCreatesTables(t *testing.T) {
	dsn := testdb.EmptyDSN(t)
	ctx := t.Context()
	inspect, err := store.OpenReadOnly(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer inspect.Close()
	tableCount := func() int {
		var n int
		if err := inspect.Pool().QueryRow(ctx, "SELECT count(*) FROM pg_tables WHERE schemaname=current_schema()").Scan(&n); err != nil {
			t.Fatal(err)
		}
		return n
	}
	owner := uuid.New()
	file, _ := targetFor(t, owner)
	for _, name := range []string{"statsu", "plan", "status", "begin", "switch", "abort"} {
		args := []string{name, "--owner", owner.String()}
		if name == "begin" || name == "switch" {
			args = append(args, "--target", file)
		}
		code, out := runCLI(t, dsn, args...)
		if code == 0 || tableCount() != 0 {
			t.Fatalf("%s touched the schema or unexpectedly succeeded: %d %s", name, code, out)
		}
	}
	for i := 0; i < 2; i++ {
		code, out := runCLI(t, dsn, "migrate", "--owner", owner.String())
		if code != 0 || !strings.Contains(out, `"schema":"ready"`) || tableCount() == 0 {
			t.Fatalf("explicit schema preparation: %d %s", code, out)
		}
	}
	_, err = inspect.Pool().Exec(ctx, "UPDATE subjects SET status=status WHERE false")
	var pgErr *pgconn.PgError
	if !errors.As(err, &pgErr) || pgErr.Code != "25006" {
		t.Fatalf("read-only default not enforced: %v", err)
	}
	code, out := runCLI(t, dsn, "status", "--owner", owner.String())
	if code != 0 || !strings.Contains(out, `"migration":null`) {
		t.Fatalf("read-only status: %d %s", code, out)
	}
}
