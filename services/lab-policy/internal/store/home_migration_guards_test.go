package store_test

import (
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func migrationMember(t *testing.T) (*store.PG, uuid.UUID, store.HomeMigrationTarget) {
	t.Helper()
	st := newStore(t)
	u := uuid.New()
	if _, err := st.EnsureSubject(t.Context(), u, "migrating", ""); err != nil {
		t.Fatal(err)
	}
	readyMigrationSource(t, st, u)
	return st, u, r34TargetFor(u)
}

func TestMigrationGuardTrainingKeepsItsSource(t *testing.T) {
	st, owner, target := migrationMember(t)
	ctx := t.Context()
	now := time.Now().UTC()
	if _, err := st.Pool().Exec(ctx, `INSERT INTO training_jobs(id,owner_id,request_key,spec,status,posix_uid,volume_name,created_at,updated_at)
	    VALUES ($1,$2,$3,'{}','queued',205010,'volume',$4,$4)`, uuid.New(), owner, uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	plan, err := st.PlanHomeMigration(ctx, owner)
	if err != nil {
		t.Fatal(err)
	}
	if plan["ready_to_begin"] != false || plan["active_training"] != true {
		t.Error("planner ignored a queued training job")
	}
	if _, err := st.BeginHomeMigration(ctx, owner, target, now); err == nil {
		t.Fatal("copy started while queued training still referenced the source")
	}
}

func TestMigrationGuardCopyStopsResizeAndNewPlan(t *testing.T) {
	for _, route := range []string{"quota", "provision"} {
		t.Run(route, func(t *testing.T) {
			st, owner, target := migrationMember(t)
			ctx := t.Context()
			now := time.Now().UTC()
			if _, err := st.BeginHomeMigration(ctx, owner, target, now); err != nil {
				t.Fatal(err)
			}
			view, err := st.PlanHomeMigration(ctx, owner)
			if err != nil || view["ready_to_begin"] != false {
				t.Errorf("active checkpoint is still offered as ready: %v", err)
			}
			bigger := 2 * target.DesiredBytes
			if route == "quota" {
				err = patchHome(t, st, owner, &bigger, now)
			} else {
				_, err = st.RequestHomeProvision(ctx, owner, owner, &bigger, now)
			}
			if err == nil {
				t.Error("source volume resized during copy")
			}
			var pending int
			if err := st.Pool().QueryRow(ctx, "SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1", owner).Scan(&pending); err != nil || pending != 0 {
				t.Fatalf("unexpected task count %d, err %v", pending, err)
			}
		})
	}
}

func TestMigrationGuardSwitchRechecksSource(t *testing.T) {
	st, owner, target := migrationMember(t)
	ctx := t.Context()
	now := time.Now().UTC()
	if _, err := st.BeginHomeMigration(ctx, owner, target, now); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, "UPDATE homes SET volume_name='replacement' WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	if _, err := st.SwitchHomeMigration(ctx, owner, target, now.Add(time.Second)); err == nil {
		t.Fatal("switched even though the source changed")
	}
	current, err := st.GetHome(ctx, owner)
	if err != nil || current.VolumeName != "replacement" {
		t.Fatal("stale switch overwrote a new volume")
	}
}

// The migration checkpoint remains SWITCHED after Longhorn is confirmed.
// A later ordinary resize sets PROVISIONING again, but it cannot turn back
// time and make the original NFS data authoritative.
func TestMigrationGuardCannotAbortAfterLaterResize(t *testing.T) {
	st, owner, target := migrationMember(t)
	ctx := t.Context()
	now := time.Now().UTC()
	if _, err := st.BeginHomeMigration(ctx, owner, target, now); err != nil {
		t.Fatal(err)
	}
	h, err := st.SwitchHomeMigration(ctx, owner, target, now.Add(time.Second))
	if err != nil {
		t.Fatal(err)
	}
	storageReadyNamespace(t, st, owner, now)
	task, err := st.ClaimStorageTaskKind(ctx, "worker-1", "longhorn", now.Add(2*time.Second))
	if err != nil || task == nil {
		t.Fatalf("cannot claim migration: %v", err)
	}
	r := storageReport(owner, task.TaskID, task.Attempt, task.LeaseID, h.VolumeName, "READY")
	r.BackendKind = "longhorn"
	r.ProjectID, r.ExportVerified, r.ExportState = nil, nil, ""
	r.Enforce = "longhorn"
	r.Claim = h.Claim
	r.HardLimitBytes = &target.DesiredBytes
	r.Longhorn = &model.LonghornReport{
		StorageClass: target.StorageClass, CSIDriver: target.CSIDriver,
		PVCUID: uuid.NewString(), PVName: h.VolumeName, AccessMode: "RWX", Bound: true, CapacityBytes: target.DesiredBytes,
	}
	if _, err := st.ReportHomeInit(ctx, task.TaskID.String(), owner.String(), task.Attempt, task.LeaseID.String(), r.Longhorn.PVCUID, r.UID, r.GID, now.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReportStorageTask(ctx, task.TaskID, r, now.Add(4*time.Second)); err != nil {
		t.Fatalf("confirm first target: %v", err)
	}
	if _, err := st.AbortHomeMigration(ctx, owner, "already active", now.Add(4*time.Second)); err == nil {
		t.Fatal("aborted a confirmed home")
	}
	more := target.DesiredBytes * 2
	if err := patchHome(t, st, owner, &more, now.Add(5*time.Second)); err != nil {
		t.Fatal(err)
	}
	resizing, err := st.GetHome(ctx, owner)
	if err != nil || resizing.Status != model.HomeProvisioning || resizing.ProvisionTaskID == nil {
		t.Fatalf("missing second task: %v", err)
	}
	_, abort := st.AbortHomeMigration(ctx, owner, "old checkpoint", now.Add(6*time.Second))
	current, err := st.GetHome(ctx, owner)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("abort rejected %t, current backend %s, status %s", abort != nil, current.BackendKind, current.Status)
	if abort == nil || current.BackendKind != "longhorn" || current.VolumeName != target.Volume || current.ProvisionTaskID == nil || *current.ProvisionTaskID != *resizing.ProvisionTaskID {
		t.Fatal("late abort can detach a previously confirmed volume")
	}
}

// Initialization is bound to a particular PVC. An aborted switch must not
// carry its failed target's receipt or errors into a new attempt.
func TestMigrationGuardRetryAfterFailedInitialization(t *testing.T) {
	st, owner, target := migrationMember(t)
	ctx := t.Context()
	now := time.Now().UTC().Truncate(time.Microsecond)
	uid, gid := 10001, 10001
	storageReadyNamespace(t, st, owner, now)
	for attempt := 1; attempt <= 2; attempt++ {
		at := now.Add(time.Minute * time.Duration(attempt))
		target.Volume = "lab-home-" + uuid.NewString()
		if _, err := st.BeginHomeMigration(ctx, owner, target, at); err != nil {
			t.Fatal(err)
		}
		if _, err := st.SwitchHomeMigration(ctx, owner, target, at.Add(time.Second)); err != nil {
			t.Fatal(err)
		}
		more := target.DesiredBytes * 2
		if err := patchHome(t, st, owner, &more, at.Add(1500*time.Millisecond)); err == nil {
			t.Fatal("changed a pending migration target")
		}
		task, err := st.ClaimStorageTaskKind(ctx, "worker-1", "longhorn", at.Add(2*time.Second))
		if err != nil || task == nil {
			t.Fatalf("claim: %v", err)
		}
		if _, err := st.ReportHomeInit(ctx, task.TaskID.String(), owner.String(), task.Attempt, task.LeaseID.String(), uuid.NewString(), &uid, &gid, at.Add(3*time.Second)); err != nil {
			t.Fatalf("init receipt for target %d: %v", attempt, err)
		}
		if attempt == 2 {
			return
		}
		failed := storageReport(owner, task.TaskID, task.Attempt, task.LeaseID, target.Volume, "FAILED")
		failed.ErrorCode = "not_bound"
		failed.Retryable = true
		// The unconfirmed volume's usage belongs to the task, not to the
		// old source if this switch is rolled back.
		failedUsage := int64(16 << 20)
		failed.UsedBytes = &failedUsage
		if _, err := st.ReportStorageTask(ctx, task.TaskID, failed, at.Add(4*time.Second)); err != nil {
			t.Fatal(err)
		}
		failure, err := st.GetHome(ctx, owner)
		if err != nil || failure.LastErrorAt == nil || !failure.LastErrorAt.Equal(at.Add(4*time.Second).Truncate(time.Microsecond)) {
			t.Error("missing original failure time")
		}
		if _, err := st.AbortHomeMigration(ctx, owner, "return to original", at.Add(5*time.Second)); err != nil {
			t.Fatal(err)
		}
		home, err := st.GetHome(ctx, owner)
		if err != nil || home.BackendKind != "nfs" || home.Status != model.HomeReady {
			t.Fatalf("old home not restored: %+v %v", home, err)
		}
		if home.LastErrorCode != "" || home.LastErrorRetry || home.LastErrorAt != nil || home.UsedBytes != nil {
			t.Error("failed target usage or error persisted on restored source")
		}
	}
}
