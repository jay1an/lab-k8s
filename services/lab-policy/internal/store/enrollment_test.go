package store_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestStudentSetupConcurrentAndReplayed(t *testing.T) {
	ctx := context.Background()
	st := newStore(t)
	owner, actor := uuid.New(), uuid.New()
	if err := st.BootstrapAdmin(ctx, actor, "manager"); err != nil {
		t.Fatal(err)
	}
	if _, err := st.EnsureSubject(ctx, owner, "newcomer", ""); err != nil {
		t.Fatal(err)
	}
	view, err := st.StudentSetup(ctx, owner)
	if err != nil || view.Stage != "available" || len(view.Options) != 2 {
		t.Fatalf("preview %+v %v", view, err)
	}
	// The first candidate is already in use by a manually allocated user.
	for _, n := range []int{200000, 200001} {
		id := uuid.New()
		if _, err := st.EnsureSubject(ctx, id, "older-"+id.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
		if _, err := st.RegisterHomeIdentity(ctx, id, n, n, "existing-"+id.String()[:8], time.Now()); err != nil {
			t.Fatal(err)
		}
	}
	var wg sync.WaitGroup
	now := time.Now().UTC()
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			res, err := st.EnrollStudent(ctx, owner, actor, "newcomer", "starter", now)
			if err != nil || res.Stage != "namespace" || res.Profile != "starter" {
				t.Errorf("enroll %+v %v", res, err)
			}
		}()
	}
	wg.Wait()
	if t.Failed() {
		return
	}
	var count int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1`, owner).Scan(&count); err != nil || count != 1 {
		t.Fatalf("tasks %d %v", count, err)
	}
	identity, err := st.GetHomeIdentity(ctx, owner)
	if err != nil || identity.UID <= 200001 || identity.UID != identity.GID {
		t.Fatalf("identity %+v %v", identity, err)
	}
	if _, err := st.EnrollStudent(ctx, owner, actor, "newcomer", "research", now); err == nil {
		t.Fatal("changed managed profile")
	}
	const home = int64(20) << 30
	ds, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, u := range ds.Users {
		if u.UserID != owner {
			if u.ManagedStudent {
				t.Fatal("enrolled another user")
			}
			continue
		}
		found = true
		if !u.ManagedStudent || u.Quota.GPUTotal != 0 || u.Quota.ScratchBytes != 0 || u.Quota.Pods != 1 ||
			u.Quota.HomeStorageBytes != home || u.Quota.CPUMillicores != 2000 || u.Quota.MemoryBytes != 8<<30 ||
			u.Home.UID == nil || *u.Home.UID != identity.UID || u.Home.BackendKind != "longhorn" || u.Home.Initialized || u.Home.Ready ||
			u.Home.Namespace != model.NamespaceFor(owner) || u.Home.Claim != model.HomeClaim(owner) || u.Exchange != nil || u.Home.BackupEnabled {
			t.Fatalf("unexpected projection %+v", u)
		}
	}
	if !found {
		t.Fatal("user missing")
	}
	storageReadyNamespace(t, st, owner, now)
	claim, err := st.ClaimStorageTaskKind(ctx, "runtime", "longhorn", now)
	if err != nil || claim == nil || claim.QuotaBytes != home {
		t.Fatalf("claim %+v %v", claim, err)
	}
	expectedSetupStage(t, st, owner, "storage")
	report := model.StorageTaskReport{CoderUserID: owner, Namespace: claim.Namespace, Attempt: claim.Attempt, LeaseID: claim.LeaseID,
		WorkerID: "runtime", Status: "FAILED", ErrorCode: "home_not_ready", Retryable: true}
	if _, err := st.ReportStorageTask(ctx, claim.TaskID, report, now); err != nil {
		t.Fatal(err)
	}
	expectedSetupStage(t, st, owner, "failed")
	disk := uuid.New().String()
	init := func(task *model.StorageTask) error {
		_, err := st.ReportHomeInit(ctx, task.TaskID.String(), owner.String(), task.Attempt, task.LeaseID.String(), disk, &identity.UID, &identity.GID, now)
		return err
	}
	if err := init(claim); err == nil {
		t.Fatal("retired lease initialized the disk")
	}
	retry, err := st.RequestHomeProvision(ctx, owner, actor, nil, now)
	if err != nil || retry.ProvisionTaskID == nil || *retry.ProvisionTaskID == claim.TaskID || retry.UID == nil || *retry.UID != identity.UID {
		t.Fatalf("retry %+v %v", retry, err)
	}
	expectedSetupStage(t, st, owner, "storage")
	second, err := st.ClaimStorageTaskKind(ctx, "runtime", "longhorn", now)
	if err != nil || second == nil {
		t.Fatalf("new lease: %+v %v", second, err)
	}
	ready := true
	completed := model.StorageTaskReport{
		CoderUserID: owner, Namespace: second.Namespace, Attempt: second.Attempt, LeaseID: second.LeaseID,
		WorkerID: "runtime", Status: "READY", Claim: model.HomeClaim(owner), Volume: "pvc-" + disk,
		UID: &identity.UID, GID: &identity.GID, HardLimitBytes: &second.QuotaBytes, Enforce: "longhorn",
		HomeReady: &ready, NamespaceReady: &ready, BackendKind: "longhorn",
		Longhorn: &model.LonghornReport{StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io",
			PVCUID: disk, PVName: "pvc-" + disk, AccessMode: "RWX", Bound: true, CapacityBytes: home, Filesystem: "ext4"},
	}
	if _, err := st.ReportStorageTask(ctx, second.TaskID, completed, now); err == nil {
		t.Fatal("disk ready before initialization")
	}
	if err := init(second); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReportStorageTask(ctx, second.TaskID, completed, now); err != nil {
		t.Fatal(err)
	}
	expectedSetupStage(t, st, owner, "ready")
}

func expectedSetupStage(t *testing.T, st *store.PG, owner uuid.UUID, stage string) {
	t.Helper()
	view, err := st.StudentSetup(context.Background(), owner)
	if err != nil || view.Stage != stage || len(view.Options) > 0 {
		t.Fatalf("expected %s, got %+v %v", stage, view, err)
	}
}

func TestStudentSetupLeavesCustomAndSuspendedAccountsUntouched(t *testing.T) {
	ctx := context.Background()
	st := newStore(t)
	actor, other := uuid.New(), uuid.New()
	if err := st.BootstrapAdmin(ctx, actor, "manager"); err != nil {
		t.Fatal(err)
	}
	if err := st.BootstrapAdmin(ctx, other, "other-admin"); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	for _, query := range []string{
		`UPDATE subjects SET status='suspended' WHERE coder_user_id=$1`,
		`UPDATE budgets SET max_workspaces=4 WHERE coder_user_id=$1`,
		`UPDATE homes SET uid=500123 WHERE coder_user_id=$1`,
		`UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1`,
	} {
		owner := uuid.New()
		if _, err := st.EnsureSubject(ctx, owner, "student-"+owner.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
		if _, err := st.Pool().Exec(ctx, query, owner); err != nil {
			t.Fatal(err)
		}
		expectedSetupStage(t, st, owner, "blocked")
		if _, err := st.EnrollStudent(ctx, owner, actor, "student-"+owner.String()[:8], "starter", now); err == nil {
			t.Fatal("overrode an existing account")
		}
	}
	expectedSetupStage(t, st, other, "blocked")
	if _, err := st.EnrollStudent(ctx, other, actor, "other-admin", "starter", now); err == nil {
		t.Fatal("enrolled an admin")
	}
	var count int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM home_identities`).Scan(&count); err != nil || count != 0 {
		t.Fatalf("unexpected identity %d %v", count, err)
	}
}
