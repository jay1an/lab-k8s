package store_test

import (
	"context"
	"fmt"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/testdb"
	"lab.internal/lab-policy/migrations"
)

// Replay the actual schema up to 0041 with a pending application already in
// it. Use an independent transaction-local schema so the normal fixture and
// its migration ledger are never rewritten.
func TestPendingRequestUpgrade(t *testing.T) {
	db := testdb.Open(t)
	ctx := context.Background()
	tx, err := db.Pool().Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback(ctx)
	run := func(sql string, args ...any) int64 {
		t.Helper()
		tag, err := tx.Exec(ctx, sql, args...)
		if err != nil {
			t.Fatal(err)
		}
		return tag.RowsAffected()
	}
	schema := fmt.Sprintf("upgrade_%x", uuid.New().ID())
	run("CREATE SCHEMA " + schema)
	run("SET LOCAL search_path = " + schema)
	const target = "0042_pending_request_use.sql"
	ordered, err := migrations.FS.ReadDir(".")
	if err != nil {
		t.Fatal(err)
	}
	migrate := func(name string) {
		t.Helper()
		script, err := migrations.FS.ReadFile(name)
		if err != nil {
			t.Fatal(err)
		}
		run(string(script))
	}
	for _, file := range ordered {
		if file.Name() >= target {
			break
		}
		migrate(file.Name())
	}
	owner, prior, job := uuid.New(), uuid.New(), uuid.New()
	run("INSERT INTO subjects(coder_user_id,username) VALUES ($1,'previous')", owner)
	const add = `INSERT INTO access_requests(id,subject_id,status,pool_id,cpu_millicores,memory_bytes,gpu_standard,
        gpu_premium,duration_seconds,reason,gpu_scope)
        VALUES ($1,$2,'PENDING','gpu-standard',0,0,1,0,300,'保留这条记录',$3) ON CONFLICT DO NOTHING`
	if run(add, prior, owner, "tier_extra") != 1 || run(add, job, owner, "training") != 0 {
		t.Fatal("legacy pending constraint missing")
	}
	saved := func() string {
		var body string
		if err := tx.QueryRow(ctx, "SELECT to_jsonb(r)::text FROM access_requests r WHERE id=$1", prior).Scan(&body); err != nil {
			t.Fatal(err)
		}
		return body
	}
	before := saved()
	migrate(target)
	if saved() != before || run(add, job, owner, "training") != 1 {
		t.Fatal("upgrade must keep the entire original request and allow a separate training application")
	}
	for _, scope := range []string{"tier", "tier_extra", "type", "training"} {
		if run(add, uuid.New(), owner, scope) != 0 {
			t.Fatalf("duplicate pending application for %s", scope)
		}
	}
}
