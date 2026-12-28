package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func readyStorageHome(t *testing.T, st *store.PG, u uuid.UUID, actual, used int64, now time.Time) {
	t.Helper()
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET home_bytes=$2 WHERE coder_user_id=$1`, u, actual); err != nil {
		t.Fatal(err)
	}
	storageReadyNamespace(t, st, u, now)
	if _, err := st.RequestHomeProvision(ctx, u, u, nil, now); err != nil {
		t.Fatal(err)
	}
	task, err := st.ClaimStorageTask(ctx, "worker-1", now.Add(time.Second))
	if err != nil || task == nil {
		t.Fatalf("claim: %v %v", task, err)
	}
	report := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "READY")
	report.HardLimitBytes = &actual
	report.UsedBytes = &used
	if _, err := st.ReportStorageTask(ctx, task.TaskID, report, now.Add(2*time.Second)); err != nil {
		t.Fatal(err)
	}
}

func patchHome(t *testing.T, st *store.PG, u uuid.UUID, target *int64, now time.Time) error {
	t.Helper()
	return st.UpdateSubject(t.Context(), u, u, store.SubjectPatch{
		ExpectedRevision: settingsVersion(t, st, u),
		Limits:           model.BudgetEdit{"home_bytes": target}, Reason: "r14 test",
	}, now)
}

func TestHomeInitialProvisionKeepsConfirmedQuotaNull(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	home, err := st.RequestHomeProvision(context.Background(), u, u, nil, now)
	if err != nil {
		t.Fatal(err)
	}
	if home.HardLimitBytes != nil {
		t.Fatalf("initial request wrote confirmed quota %d", *home.HardLimitBytes)
	}
	var hard *int64
	if err := st.Pool().QueryRow(context.Background(), `SELECT hard_limit_bytes FROM homes WHERE coder_user_id=$1`, u).Scan(&hard); err != nil {
		t.Fatal(err)
	}
	if hard != nil {
		t.Fatalf("database hard limit = %d, want null", *hard)
	}
}

func TestHomeTargetWithoutHomeOnlyUpdatesBudget(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	target := int64(64 << 20)
	if err := patchHome(t, st, u, &target, now); err != nil {
		t.Fatal(err)
	}
	home, err := st.GetHome(context.Background(), u)
	if err != nil {
		t.Fatal(err)
	}
	if home.Status != model.HomeNotConfigured || home.ProvisionTaskID != nil {
		t.Fatalf("unexpected home after target-only change: %+v", home)
	}
	var count int
	if err := st.Pool().QueryRow(context.Background(), `SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1`, u).Scan(&count); err != nil {
		t.Fatal(err)
	}
	if count != 0 {
		t.Fatalf("target-only change created %d tasks", count)
	}
}

func TestHomeResizeCreatesTaskAndKeepsOldActual(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 32<<20, 8<<20, now)
	target := int64(64 << 20)
	if err := patchHome(t, st, u, &target, now.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	home, err := st.GetHome(context.Background(), u)
	if err != nil {
		t.Fatal(err)
	}
	if home.Status != model.HomeProvisioning || home.HardLimitBytes == nil || *home.HardLimitBytes != 32<<20 {
		t.Fatalf("resize target was written as actual: %+v", home)
	}
	var operation string
	var previous int64
	var quota int64
	if err := st.Pool().QueryRow(context.Background(), `SELECT operation, previous_quota_bytes, quota_bytes
		FROM storage_tasks WHERE task_id=$1`, *home.ProvisionTaskID).Scan(&operation, &previous, &quota); err != nil {
		t.Fatal(err)
	}
	if operation != "resize" || previous != 32<<20 || quota != target {
		t.Fatalf("task = %s prev=%d quota=%d", operation, previous, quota)
	}
	ds, err := st.DesiredStateSnapshot(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(ds.Users) != 1 || ds.Users[0].Quota.HomeStorageBytes != target {
		t.Fatalf("desired during resize = %+v, want max(target, actual)=%d", ds.Users, target)
	}
	task, err := st.ClaimStorageTask(context.Background(), "worker-1", now.Add(4*time.Second))
	if err != nil || task == nil {
		t.Fatalf("claim: %v %v", task, err)
	}
	if task.Operation != "resize" || task.PreviousQuotaBytes == nil || *task.PreviousQuotaBytes != 32<<20 {
		t.Fatalf("claim did not expose resize: %+v", task)
	}
	report := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "READY")
	report.HardLimitBytes = &target
	used := int64(16 << 20)
	report.UsedBytes = &used
	if _, err := st.ReportStorageTask(context.Background(), task.TaskID, report, now.Add(5*time.Second)); err != nil {
		t.Fatal(err)
	}
	home, err = st.GetHome(context.Background(), u)
	if err != nil {
		t.Fatal(err)
	}
	if home.Status != model.HomeReady || home.HardLimitBytes == nil || *home.HardLimitBytes != target ||
		home.UsedBytes == nil || *home.UsedBytes != used {
		t.Fatalf("resize did not converge: %+v", home)
	}
	ds, err = st.DesiredStateSnapshot(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(ds.Users) != 1 || ds.Users[0].Quota.HomeStorageBytes != target {
		t.Fatalf("desired home_storage_bytes = %+v", ds.Users)
	}
}

func TestHomeResizeRejectsUsedAndActiveWork(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 64<<20, 32<<20, now)
	tooSmall := int64(16 << 20)
	if err := patchHome(t, st, u, &tooSmall, now.Add(3*time.Second)); err == nil {
		t.Fatal("shrink below used bytes accepted")
	}
	if _, err := st.Pool().Exec(context.Background(), `INSERT INTO reservations
		(id, subject_id, workspace_id, pool_id, cpu_millicores, memory_bytes, gpu_standard,
		 gpu_premium, scratch_bytes, state, adds_workspace, build_intent_id, created_at, expires_at)
		VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,'RESERVED',false,$4,$5,$6)`,
		uuid.New(), u, uuid.New(), uuid.New(), now, now.Add(time.Hour)); err != nil {
		t.Fatal(err)
	}
	bigger := int64(128 << 20)
	if err := patchHome(t, st, u, &bigger, now.Add(4*time.Second)); err == nil {
		t.Fatal("resize with active reservation accepted")
	}
}

func TestHomeResizeIdempotencyAndLeasedConflict(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 32<<20, 1<<20, now)
	target := int64(64 << 20)
	if err := patchHome(t, st, u, &target, now.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	first, _ := st.GetHome(context.Background(), u)
	firstTask := *first.ProvisionTaskID
	if err := patchHome(t, st, u, &target, now.Add(4*time.Second)); err != nil {
		t.Fatal(err)
	}
	same, _ := st.GetHome(context.Background(), u)
	if same.ProvisionTaskID == nil || *same.ProvisionTaskID != firstTask {
		t.Fatal("same target did not reuse the task")
	}
	if _, err := st.ClaimStorageTask(context.Background(), "worker-1", now.Add(5*time.Second)); err != nil {
		t.Fatal(err)
	}
	if err := patchHome(t, st, u, &target, now.Add(6*time.Second)); err != nil {
		t.Fatalf("same target while leased should be idempotent: %v", err)
	}
	other := int64(128 << 20)
	if err := patchHome(t, st, u, &other, now.Add(7*time.Second)); err == nil {
		t.Fatal("different target while leased accepted")
	}
}

func TestHomeResizeFailureRetriesWithNewTask(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 32<<20, 1<<20, now)
	target := int64(64 << 20)
	if err := patchHome(t, st, u, &target, now.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	oldHome, _ := st.GetHome(context.Background(), u)
	oldTask := *oldHome.ProvisionTaskID
	task, _ := st.ClaimStorageTask(context.Background(), "worker-1", now.Add(4*time.Second))
	failed := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "FAILED")
	failed.ErrorCode = "resize_failed"
	failed.ErrorMessage = "synthetic failure"
	failed.Retryable = true
	if _, err := st.ReportStorageTask(context.Background(), task.TaskID, failed, now.Add(5*time.Second)); err != nil {
		t.Fatal(err)
	}
	home, _ := st.GetHome(context.Background(), u)
	if home.Status != model.HomeFailed || home.HardLimitBytes == nil || *home.HardLimitBytes != 32<<20 {
		t.Fatalf("failure lost confirmed value: %+v", home)
	}
	cpu := int64(3000)
	if err := st.UpdateSubject(t.Context(), u, u, store.SubjectPatch{
		ExpectedRevision: settingsVersion(t, st, u), Limits: model.BudgetEdit{"cpu_millicores": &cpu}, Reason: "only CPU",
	}, now.Add(5500*time.Millisecond)); err != nil {
		t.Fatal(err)
	}
	unchanged, err := st.GetHome(t.Context(), u)
	if err != nil || unchanged.Status != model.HomeFailed || unchanged.ProvisionTaskID == nil || *unchanged.ProvisionTaskID != oldTask {
		t.Fatalf("CPU edit retried failed resize: %+v %v", unchanged, err)
	}
	if err := patchHome(t, st, u, &target, now.Add(6*time.Second)); err != nil {
		t.Fatal(err)
	}
	retryHome, _ := st.GetHome(context.Background(), u)
	if retryHome.LastErrorAt != nil || retryHome.LastErrorRetry || retryHome.LastErrorCode != "" || retryHome.LastErrorMsg != "" {
		t.Fatal("retry inherited errors from the previous task")
	}
	if retryHome.ProvisionTaskID == nil || *retryHome.ProvisionTaskID == oldTask {
		t.Fatal("retry reused the terminal FAILED task")
	}
	if _, err := st.ClaimStorageTask(context.Background(), "worker-2", now.Add(7*time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReportStorageTask(context.Background(), oldTask, failed, now.Add(8*time.Second)); err == nil {
		t.Fatal("old task result overwrote the new generation")
	}
}

func TestInitialProvisionFailedRetryIsClaimable(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	storageReadyNamespace(t, st, u, now)
	if _, err := st.RequestHomeProvision(context.Background(), u, u, nil, now); err != nil {
		t.Fatal(err)
	}
	task, _ := st.ClaimStorageTask(context.Background(), "worker-1", now.Add(time.Second))
	failed := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "FAILED")
	failed.ErrorCode = "provision_failed"
	if _, err := st.ReportStorageTask(context.Background(), task.TaskID, failed, now.Add(2*time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RequestHomeProvision(context.Background(), u, u, nil, now.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	retry, err := st.ClaimStorageTask(context.Background(), "worker-2", now.Add(4*time.Second))
	if err != nil || retry == nil {
		t.Fatalf("failed provision retry is not claimable: %v %v", retry, err)
	}
	if retry.TaskID == task.TaskID {
		t.Fatal("retry reused the FAILED task")
	}
}

func TestHomeTargetAlignmentAndNullAfterConfigured(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 32<<20, 1<<20, now)
	bad := int64(32<<20 + 1)
	if err := patchHome(t, st, u, &bad, now.Add(3*time.Second)); err == nil {
		t.Fatal("non-MiB target accepted")
	}
	if err := patchHome(t, st, u, nil, now.Add(4*time.Second)); err != nil {
		t.Fatalf("omitted target should preserve the budget: %v", err)
	}
	after, err := st.GetHome(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	if after.HardLimitBytes == nil || *after.HardLimitBytes != 32<<20 {
		t.Fatalf("nil target removed the configured hard limit: %+v", after)
	}
}
