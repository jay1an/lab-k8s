package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func r34TargetFor(owner uuid.UUID) store.HomeMigrationTarget {
	return store.HomeMigrationTarget{Claim: model.HomeClaim(owner), Volume: "lab-home-new",
		StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", DesiredBytes: 10 << 30}
}

func readyMigrationSource(t *testing.T, st *store.PG, u uuid.UUID) {
	t.Helper()
	readyHome(t, st, u)
	if _, err := st.RegisterHomeIdentity(t.Context(), u, 10001, 10001, "migrating", time.Now()); err != nil {
		t.Fatal(err)
	}
}

func TestMigrationGuardMissingRegistration(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	u := identityOwner(t, st)
	readyHome(t, st, u)
	plan, err := st.PlanHomeMigration(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	if plan["ready_to_begin"] != false || plan["identity_registered"] != false {
		t.Fatal("missing registration not detected in migration plan")
	}
	if _, err := st.BeginHomeMigration(ctx, u, r34TargetFor(u), time.Now()); err == nil {
		t.Fatal("migration began without initialization identity")
	}
}

func TestR34NFSHomeMigrationLifecycle(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r34", ""); err != nil {
		t.Fatal(err)
	}
	readyMigrationSource(t, st, u)
	plan, err := st.PlanHomeMigration(ctx, u)
	if err != nil || plan["ready_to_begin"] != true {
		t.Fatalf("plan: %v %v", plan, err)
	}
	m, err := st.BeginHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "test", time.Now().UTC())
	if err != nil || m.State != "COPYING" {
		t.Fatalf("begin: %+v %v", m, err)
	}
	if ok, _ := st.HomeMigrationBlocksAdmit(ctx, u); !ok {
		t.Fatal("COPYING does not block admit")
	}
	old, _ := st.GetHome(ctx, u)
	if old.BackendKind != "nfs" || old.VolumeName == "" {
		t.Fatalf("old home changed during copy: %+v", old)
	}
	if _, err := st.BeginHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "test", time.Now().UTC()); err == nil {
		t.Fatal("second begin accepted")
	}
	h, err := st.SwitchHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "test", time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if h.Status != model.HomeProvisioning || h.BackendKind != "longhorn" || h.VolumeName != "lab-home-new" ||
		h.Claim != model.HomeClaim(u) || h.StorageClass != "lab-home-longhorn" || h.CSIDriver != "driver.longhorn.io" ||
		h.UID == nil || *h.UID != 10001 || h.HardLimitBytes == nil || *h.HardLimitBytes != 10<<30 {
		t.Fatalf("switch: %+v", h)
	}
	if h.Status == model.HomeReady {
		t.Fatal("switch fabricated READY")
	}
	var taskCount int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1 AND status='PENDING' AND operation='provision'`, u).Scan(&taskCount); err != nil {
		t.Fatal(err)
	}
	if taskCount != 1 {
		t.Fatalf("switch did not create provision task: %d", taskCount)
	}
	if err := st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: u,
		Namespace: model.NamespaceFor(u), Ready: true, Applied: 1, Revision: 1}, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	claimed, err := st.ClaimStorageTaskKind(ctx, "r34", "longhorn", time.Now().UTC())
	if err != nil || claimed == nil || claimed.CoderUserID != u || claimed.QuotaBytes != 10<<30 {
		t.Fatalf("switch task not claimable: %+v %v", claimed, err)
	}
	var audits int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM audit_events WHERE subject_id=$1 AND action LIKE 'home.migration.%'`, u).Scan(&audits); err != nil {
		t.Fatal(err)
	}
	if audits < 2 {
		t.Fatalf("migration audits=%d", audits)
	}
	if _, err := st.SwitchHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "test", time.Now().UTC()); err == nil {
		t.Fatal("switch replay accepted")
	}
	// Before the new Home is READY, abort is a checkpointed restore to the old NFS.
	if m2, err := st.AbortHomeMigrationAudited(ctx, u, "switch report failed", u, time.Now().UTC()); err != nil || m2.State != "CANCELLED" {
		t.Fatalf("abort switch: %+v %v", m2, err)
	}
	restored, _ := st.GetHome(ctx, u)
	if restored.BackendKind != "nfs" || restored.Status != model.HomeReady || restored.VolumeName != old.VolumeName {
		t.Fatalf("restore: %+v", restored)
	}
	var taskState string
	if err := st.Pool().QueryRow(ctx, `SELECT status FROM storage_tasks WHERE task_id=$1`, claimed.TaskID).Scan(&taskState); err != nil {
		t.Fatal(err)
	}
	if taskState != "FAILED" {
		t.Fatalf("aborted task status=%s", taskState)
	}
	// A late READY cannot revive the aborted task.
	late := model.StorageTaskReport{TaskID: claimed.TaskID, CoderUserID: u, Namespace: model.NamespaceFor(u),
		Attempt: claimed.Attempt, LeaseID: claimed.LeaseID, WorkerID: "r34", Status: "READY"}
	if _, err := st.ReportStorageTask(ctx, claimed.TaskID, late, time.Now().UTC()); err == nil {
		t.Fatal("late report accepted")
	}
	// Retry begin after the aborted task is fenced.
	if _, err := st.BeginHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "retry", time.Now().UTC()); err != nil {
		t.Fatalf("retry begin: %v", err)
	}
}

func TestR34MigrationBusyAndAbort(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r34b", ""); err != nil {
		t.Fatal(err)
	}
	readyMigrationSource(t, st, u)
	bad := r34TargetFor(u)
	bad.Claim = "home-other"
	if _, err := st.BeginHomeMigrationAudited(ctx, u, bad, u, "bad", time.Now().UTC()); err == nil {
		t.Fatal("wrong-owner claim accepted")
	}
	if _, err := st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,
		 scratch_bytes,state,build_intent_id,created_at,expires_at)
		VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,'COMMITTED',$4,now(),now()+interval '1 hour')`,
		uuid.New(), u, uuid.New(), uuid.New()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.BeginHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "test", time.Now().UTC()); err == nil {
		t.Fatal("busy home began migration")
	}
	// Clear busy and abort a COPYING checkpoint; Home remains untouched.
	if _, err := st.Pool().Exec(ctx, `UPDATE reservations SET state='RELEASED',released_at=now() WHERE subject_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	if _, err := st.BeginHomeMigrationAudited(ctx, u, r34TargetFor(u), u, "test", time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.AbortHomeMigrationAudited(ctx, u, "copy failed", u, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	h, _ := st.GetHome(ctx, u)
	if h.BackendKind != "nfs" || h.Status != model.HomeReady {
		t.Fatalf("abort changed home: %+v", h)
	}
	if ok, _ := st.HomeMigrationBlocksAdmit(ctx, u); ok {
		t.Fatal("cancelled migration still blocks")
	}
}
