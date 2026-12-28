package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/testcli"
	"lab.internal/lab-policy/internal/testdb"
)

var cliBin testcli.Binary

func TestMain(m *testing.M) { cliBin.RunTests(m) }

func runCLI(t *testing.T, dsn string, args ...string) (int, string) {
	t.Helper()
	cmd := cliBin.Command(args...)
	cmd.Env = append(os.Environ(), "LAB_POLICY_DATABASE_URL="+dsn)
	var out bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &out
	err := cmd.Run()
	if err == nil {
		return 0, out.String()
	}
	if ee, ok := err.(*exec.ExitError); ok {
		return ee.ExitCode(), out.String()
	}
	t.Fatalf("run: %v", err)
	return 0, ""
}

func TestR34JCLIRequiresPlatformAdminActor(t *testing.T) {
	st := testdb.Open(t)
	ctx := context.Background()
	admin, owner, plain := uuid.New(), uuid.New(), uuid.New()
	for _, x := range []struct {
		id   uuid.UUID
		name string
	}{{admin, "r34ja"}, {owner, "r34jo"}, {plain, "r34jp"}} {
		if _, err := st.EnsureSubject(ctx, x.id, x.name, ""); err != nil {
			t.Fatal(err)
		}
	}
	if err := st.BootstrapAdmin(ctx, admin, "r34ja"); err != nil {
		t.Fatal(err)
	}
	ready := func(u uuid.UUID, number int) {
		if _, err := st.RegisterHomeIdentity(ctx, u, number, number, "legacy-"+u.String()[:8], time.Now()); err != nil {
			t.Fatal(err)
		}
		vol := "lab-home-" + u.String()
		claim := model.HomeClaim(u)
		if _, err := st.Pool().Exec(ctx, `UPDATE homes SET status='READY',hard_limit_bytes=$2,uid=$5,gid=$5,
			project_id=100000,volume_name=$3,claim=$4,backend_kind='nfs',enforce='project_quota' WHERE coder_user_id=$1`,
			u, int64(100<<30), vol, claim, number); err != nil {
			t.Fatal(err)
		}
	}
	ready(admin, 10000)
	ready(owner, 10001)
	ready(plain, 10002)
	ownerFile, _ := targetFor(t, owner)
	plainFile, _ := targetFor(t, plain)
	code, out := runCLI(t, testdb.DSN(st), "plan", "--owner", admin.String())
	if code != 0 || !bytes.Contains([]byte(out), []byte(`"is_admin":true`)) {
		t.Fatalf("plan admin: %d %s", code, out)
	}
	for _, step := range []struct {
		action string
		state  string
	}{{"begin", "COPYING"}, {"switch", "SWITCHED"}, {"abort", "CANCELLED"}} {
		args := []string{step.action, "--owner", owner.String(), "--actor", admin.String(), "--reason", "test"}
		if step.action != "abort" {
			args = append(args, "--target", ownerFile)
		}
		code, out := runCLI(t, testdb.DSN(st), args...)
		if code != 0 {
			t.Fatalf("admin %s: %d %s", step.action, code, out)
		}
		code, out = runCLI(t, testdb.DSN(st), "status", "--owner", owner.String())

		var status struct{ State string }
		if code != 0 || json.Unmarshal([]byte(out), &status) != nil || status.State != step.state {
			t.Fatalf("status after %s: %d %s", step.action, code, out)
		}
	}
	code, out = runCLI(t, testdb.DSN(st), "begin", "--owner", plain.String(), "--target", plainFile, "--actor", plain.String(), "--reason", "no")
	if code == 0 {
		t.Fatal("non-admin begin succeeded")
	}
	if _, err := st.GetHomeMigration(ctx, plain); err == nil {
		t.Fatal("non-admin begin changed state")
	}
}
