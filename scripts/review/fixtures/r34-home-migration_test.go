package store_test

import (
	"context"
	"encoding/json"
	"os"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func coordinatorR34Owner(t *testing.T, st *store.PG) (uuid.UUID, store.HomeMigrationTarget) {
	t.Helper()
	u := uuid.New()
	if _, err := st.EnsureSubject(context.Background(), u, "coordinator-r34", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	storageReadyNamespace(t, st, u, time.Now().UTC())
	return u, store.HomeMigrationTarget{Claim: model.HomeClaim(u), Volume: "pvc-" + uuid.NewString(),
		StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", DesiredBytes: 10 << 30}
}

func TestCoordinatorR34CopyGateUsesActualAdmit(t *testing.T) {
	st := newStore(t)
	u, target := coordinatorR34Owner(t, st)
	cpu, _, _ := seedPools(t, st)
	if _, err := st.BeginHomeMigration(context.Background(), u, target, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	r, d, err := st.Admit(context.Background(), store.AdmitInput{SubjectID: u, WorkspaceID: uuid.New(),
		TemplateID: cpu, TemplateVersionID: uuid.New(), BuildID: uuid.New(), BuildIntentID: uuid.New(),
		Transition: "start", Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, Now: time.Now().UTC()})
	if err != nil || r != nil || d.Allow || d.Err == nil || d.Err.Code != model.CodeHomeNotReady {
		t.Fatalf("actual Admit did not enforce the copy gate: reservation=%v decision=%+v error=%v", r, d, err)
	}
}

func TestCoordinatorR34SwitchHasClaimableRuntimeTask(t *testing.T) {
	st := newStore(t)
	u, target := coordinatorR34Owner(t, st)
	ctx := context.Background()
	if _, err := st.BeginHomeMigration(ctx, u, target, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	h, err := st.SwitchHomeMigration(ctx, u, target, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	task, err := st.ClaimStorageTaskKind(ctx, "coordinator-r34-runtime", "longhorn", time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if task == nil {
		t.Fatalf("switch left Home %s without a task the real Runtime can claim", h.Status)
	}
	if task.CoderUserID != u || task.QuotaBytes != target.DesiredBytes {
		t.Fatalf("wrong runtime task: %+v", task)
	}
}

func TestCoordinatorR34RejectsOtherOwnerClaim(t *testing.T) {
	st := newStore(t)
	u, target := coordinatorR34Owner(t, st)
	target.Claim = model.HomeClaim(uuid.New())
	if _, err := st.BeginHomeMigration(context.Background(), u, target, time.Now().UTC()); err == nil {
		t.Fatal("begin accepted a canonical Home claim belonging to a different owner")
	}
}

func TestCoordinatorR34MigrationWritesAudit(t *testing.T) {
	st := newStore(t)
	u, target := coordinatorR34Owner(t, st)
	ctx := context.Background()
	count := func() int {
		var n int
		if err := st.Pool().QueryRow(ctx, "SELECT count(*) FROM audit_events WHERE subject_id=$1", u).Scan(&n); err != nil {
			t.Fatal(err)
		}
		return n
	}
	before := count()
	if _, err := st.BeginHomeMigration(ctx, u, target, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.SwitchHomeMigration(ctx, u, target, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if path := os.Getenv("R34_REVIEW_CAPTURE"); path != "" {
		b, err := json.Marshal(map[string]string{"owner": u.String(), "dsn": testdb.DSN(st)})
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, b, 0600); err != nil {
			t.Fatal(err)
		}
	}
	if after := count(); after <= before {
		t.Fatalf("begin/switch wrote no audit events: before=%d after=%d", before, after)
	}
}
