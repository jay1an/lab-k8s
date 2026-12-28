package store_test

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

const storageHomeBytes = int64(32 << 20)

// storageUserWithBudget creates a subject whose Home quota is configured.
func storageUserWithBudget(t *testing.T, st *store.PG) uuid.UUID {
	t.Helper()
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "storage-r4", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET home_bytes=$2 WHERE coder_user_id=$1`,
		u, storageHomeBytes); err != nil {
		t.Fatal(err)
	}
	return u
}

func storageReadyNamespace(t *testing.T, st *store.PG, u uuid.UUID, now time.Time) {
	t.Helper()
	if err := st.UpsertNamespaceStatus(context.Background(), model.NamespaceStatusRow{
		CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 3, Revision: 1,
	}, now); err != nil {
		t.Fatal(err)
	}
}

func storageReport(u, task uuid.UUID, attempt int, lease uuid.UUID, volume, status string) model.StorageTaskReport {
	claim := model.HomeClaim(u)
	uid, gid, project := 10001, 10001, 100001
	hard := storageHomeBytes
	yes := true
	return model.StorageTaskReport{
		TaskID: task, CoderUserID: u, Namespace: model.NamespaceFor(u),
		Attempt: attempt, LeaseID: lease, WorkerID: "worker-1", Status: status,
		Claim: claim, Volume: volume, UID: &uid, GID: &gid, ProjectID: &project,
		HardLimitBytes: &hard, Enforce: "project-quota",
		NamespaceReady: &yes, HomeReady: &yes, ExportVerified: &yes, ExportState: "STATIC",
	}
}

func homeVolume(u uuid.UUID) string {
	return "lab-home-" + strings.ReplaceAll(u.String(), "-", "")
}

func TestStorageQueueRecordIsCreatedAndReused(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	home, err := st.RequestHomeProvision(ctx, u, u, nil, now)
	if err != nil {
		t.Fatal(err)
	}
	if home.Status != model.HomeProvisioning || home.ProvisionTaskID == nil {
		t.Fatalf("home not provisioning: %+v", home)
	}
	var count int
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1`, u).Scan(&count); err != nil {
		t.Fatal(err)
	}
	if count != 1 {
		t.Fatalf("expected one queued task, got %d", count)
	}
	var taskID uuid.UUID
	if err := st.Pool().QueryRow(ctx, `SELECT task_id FROM storage_tasks WHERE coder_user_id=$1`, u).Scan(&taskID); err != nil {
		t.Fatal(err)
	}
	if *home.ProvisionTaskID != taskID {
		t.Fatalf("home task %s differs from queue task %s", *home.ProvisionTaskID, taskID)
	}
	// A retry returns the same task rather than minting a second identity.
	again, err := st.RequestHomeProvision(ctx, u, u, nil, now.Add(time.Second))
	if err != nil {
		t.Fatal(err)
	}
	if again.ProvisionTaskID == nil || *again.ProvisionTaskID != taskID {
		t.Fatalf("retry changed the task: %+v", again)
	}
	if err := st.Pool().QueryRow(ctx, `SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1`, u).Scan(&count); err != nil {
		t.Fatal(err)
	}
	if count != 1 {
		t.Fatalf("retry created %d tasks", count)
	}
}

func TestStorageClaimRequiresWorkerAndNamespaceReady(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	if _, err := st.RequestHomeProvision(ctx, u, u, nil, now); err != nil {
		t.Fatal(err)
	}
	if task, err := st.ClaimStorageTask(ctx, "worker-1", now); err != nil || task != nil {
		t.Fatalf("claimed before NamespaceReady: %+v %v", task, err)
	}
	storageReadyNamespace(t, st, u, now)
	if _, err := st.ClaimStorageTask(ctx, "", now); err == nil {
		t.Fatal("claim without worker_id was accepted")
	}
	task, err := st.ClaimStorageTask(ctx, "worker-1", now.Add(time.Second))
	if err != nil || task == nil {
		t.Fatalf("claim: %+v %v", task, err)
	}
	if task.WorkerID != "worker-1" || task.LeaseID == uuid.Nil || task.LeasedUntil == nil || task.Username == "" {
		t.Fatalf("claim lacks lease/worker/username: %+v", task)
	}
	if task.Attempt != 1 || task.QuotaBytes != storageHomeBytes {
		t.Fatalf("unexpected claim: %+v", task)
	}
}

func TestStorageReportRequiresFullEvidenceAndFences(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	if _, err := st.RequestHomeProvision(ctx, u, u, nil, now); err != nil {
		t.Fatal(err)
	}
	storageReadyNamespace(t, st, u, now)
	task, err := st.ClaimStorageTask(ctx, "worker-1", now.Add(time.Second))
	if err != nil || task == nil {
		t.Fatalf("claim: %v", err)
	}
	report := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "READY")
	mixed := report
	mixed.Longhorn = &model.LonghornReport{StorageClass: "unexpected"}
	if _, err := st.ReportStorageTask(ctx, task.TaskID, mixed, now.Add(2*time.Second)); err == nil {
		t.Fatal("accepted mixed storage evidence")
	}
	mixed = report
	mixed.BackendKind = "unrecognized"
	if _, err := st.ReportStorageTask(ctx, task.TaskID, mixed, now.Add(2*time.Second)); err == nil {
		t.Fatal("changed the backend through a task report")
	}
	if _, err := st.ReportStorageTask(ctx, task.TaskID, model.StorageTaskReport{Status: "READY",
		HardLimitBytes: report.HardLimitBytes, Enforce: "project-quota"}, now.Add(2*time.Second)); err == nil {
		t.Fatal("incomplete READY report was accepted")
	}
	if _, err := st.ReportStorageTask(ctx, task.TaskID, model.StorageTaskReport{Status: "READY",
		Attempt: task.Attempt, LeaseID: task.LeaseID, WorkerID: "worker-1", CoderUserID: u,
		Namespace: model.NamespaceFor(u), Claim: model.HomeClaim(u), Volume: homeVolume(u),
		UID: report.UID, GID: report.GID, ProjectID: report.ProjectID,
		HardLimitBytes: report.HardLimitBytes, Enforce: "arbitrary-string",
		NamespaceReady: report.NamespaceReady, HomeReady: report.HomeReady,
		ExportVerified: report.ExportVerified, ExportState: "STATIC"}, now.Add(2*time.Second)); err == nil {
		t.Fatal("unsupported enforcement was accepted")
	}
	home, err := st.ReportStorageTask(ctx, task.TaskID, report, now.Add(3*time.Second))
	if err != nil || home.Status != model.HomeReady {
		t.Fatalf("report: %+v %v", home, err)
	}
	if _, err := st.ReportStorageTask(ctx, task.TaskID, report, now.Add(4*time.Second)); err != nil {
		t.Fatalf("identical replay must be idempotent: %v", err)
	}
	changed := report
	changed.Volume = "lab-home-00000000000000000000000000000000"
	if _, err := st.ReportStorageTask(ctx, task.TaskID, changed, now.Add(4*time.Second)); err == nil {
		t.Fatal("conflicting identity for the same status was accepted")
	}
}

func TestStorageReportRejectsStaleLeaseAndSupersededTask(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	if _, err := st.RequestHomeProvision(ctx, u, u, nil, now); err != nil {
		t.Fatal(err)
	}
	storageReadyNamespace(t, st, u, now)
	task, err := st.ClaimStorageTask(ctx, "worker-1", now.Add(time.Second))
	if err != nil || task == nil {
		t.Fatalf("claim: %v", err)
	}
	report := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "READY")
	staleAttempt := report
	staleAttempt.Attempt = task.Attempt + 1
	if _, err := st.ReportStorageTask(ctx, task.TaskID, staleAttempt, now.Add(2*time.Second)); err == nil {
		t.Fatal("stale attempt was accepted")
	}
	staleLease := report
	staleLease.LeaseID = uuid.New()
	if _, err := st.ReportStorageTask(ctx, task.TaskID, staleLease, now.Add(2*time.Second)); err == nil {
		t.Fatal("stale lease was accepted")
	}
	// A newer task becomes the Home's current provision task; the old one must
	// not be able to overwrite it.
	if _, err := st.Pool().Exec(ctx, `UPDATE storage_tasks SET status='FAILED' WHERE task_id=$1`, task.TaskID); err != nil {
		t.Fatal(err)
	}
	newTask := uuid.New()
	if _, err := st.Pool().Exec(ctx, `INSERT INTO storage_tasks (task_id, coder_user_id, namespace, quota_bytes)
		VALUES ($1,$2,$3,$4)`, newTask, u, model.NamespaceFor(u), storageHomeBytes); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE homes SET provision_task_id=$2 WHERE coder_user_id=$1`, u, newTask); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReportStorageTask(ctx, task.TaskID, report, now.Add(3*time.Second)); err == nil {
		t.Fatal("superseded task overwrote the current Home")
	}
}
