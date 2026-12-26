package store_test

import (
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func backupOwner(t *testing.T, s *store.PG, username string) uuid.UUID {
	t.Helper()
	id := uuid.New()
	if _, err := s.EnsureSubject(t.Context(), id, username, ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, s, id)
	if _, err := s.Pool().Exec(t.Context(), `UPDATE homes SET backend_kind='longhorn',
	    initialized=true, volume_name=$2,storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io'
	    WHERE coder_user_id=$1`, id, "pvc-"+id.String()); err != nil {
		t.Fatal(err)
	}
	return id
}

func requestBackup(t *testing.T, s *store.PG, owner uuid.UUID, now time.Time) uuid.UUID {
	t.Helper()
	task, err := s.RequestHomeBackup(t.Context(), owner, "manual", now)
	if err != nil {
		t.Fatal(err)
	}
	return task.BackupID
}

func claimBackup(t *testing.T, s *store.PG, now time.Time) *store.HomeBackup {
	t.Helper()
	task, err := s.ClaimHomeBackup(t.Context(), "reader", "longhorn", now)
	if err != nil || task == nil || task.LeaseUntil == nil || task.LeaseID == nil {
		t.Fatalf("claim: task=%+v err=%v", task, err)
	}
	return task
}

func TestBackupQueueKeepsAttemptAndBinding(t *testing.T) {
	s := newStore(t)
	u := backupOwner(t, s, "first")
	now := time.Now().UTC().Truncate(time.Second)
	id := requestBackup(t, s, u, now)
	if got := requestBackup(t, s, u, now.Add(time.Minute)); got != id {
		t.Fatal("repeat request started another backup")
	}
	settings, err := s.HomeBackupSettings(t.Context(), u)
	if err != nil || settings.LastAttemptAt == nil || !settings.LastAttemptAt.Equal(now) {
		t.Errorf("duplicate request moved last attempt: %+v %v", settings, err)
	}
	task := claimBackup(t, s, now.Add(2*time.Minute))
	if task.BackupID != id || task.Claim != model.HomeClaim(u) || task.Volume != "pvc-"+u.String() {
		t.Errorf("claim did not carry the current binding: %+v", task)
	}
}

func TestBackupQueueRotatesAfterLeaseTimeout(t *testing.T) {
	s := newStore(t)
	first, second := backupOwner(t, s, "first"), backupOwner(t, s, "second")
	now := time.Now().UTC().Truncate(time.Second)
	a := requestBackup(t, s, first, now)
	held := claimBackup(t, s, now)
	b := requestBackup(t, s, second, now.Add(time.Minute))
	after := held.LeaseUntil.Add(time.Second)
	if next := claimBackup(t, s, after); next.BackupID != b || next.Attempt != 1 {
		t.Fatal("long-running backup blocked the owner already waiting")
	}
	retry := claimBackup(t, s, after)
	if retry.BackupID != a || retry.Attempt != 2 || *retry.LeaseID == *held.LeaseID {
		t.Fatal("expired job was not reclaimed with a fresh lease")
	}
}

func TestBackupQueueRejectsStaleAndChangedReceipts(t *testing.T) {
	s := newStore(t)
	u := backupOwner(t, s, "first")
	now := time.Now().UTC().Truncate(time.Second)
	id := requestBackup(t, s, u, now)
	task := claimBackup(t, s, now)
	generation := "longhorn/home-backup-" + id.String()
	end := now.Add(2 * time.Minute)
	report := func(lease uuid.UUID, gen string, at time.Time) error {
		_, err := s.ReportHomeBackup(t.Context(), id, store.HomeBackupReport{
			OwnerID: u, Status: "READY", Generation: gen, ConsistencyMode: "snapshot", SourceSnapshotAt: &now,
			CompletedAt: &end, Attempt: task.Attempt, LeaseID: lease, WorkerID: task.WorkerID,
		}, at)
		return err
	}
	if err := report(*task.LeaseID, generation, end); err != nil {
		t.Fatal(err)
	}
	late := task.LeaseUntil.Add(time.Second)
	if err := report(*task.LeaseID, generation, late); err != nil {
		t.Fatalf("lost reply retry: %v", err)
	}
	if err := report(uuid.New(), generation, late); err == nil {
		t.Error("completion accepted a different lease")
	}
	if err := report(*task.LeaseID, generation+"-wrong", late); err == nil {
		t.Error("completion accepted a different generation")
	}
}

func TestBackupQueueConcurrentClicks(t *testing.T) {
	s := newStore(t)
	u := backupOwner(t, s, "first")
	now := time.Now().UTC().Truncate(time.Second)
	const clicks = 8
	type answer struct {
		task *store.HomeBackup
		err  error
	}
	start := make(chan struct{})
	results := make(chan answer, clicks)
	for i := range clicks {
		go func() {
			<-start
			task, err := s.RequestHomeBackup(t.Context(), u, "manual", now.Add(time.Duration(i)*time.Second))
			results <- answer{task, err}
		}()
	}
	close(start)
	var first *store.HomeBackup
	for range clicks {
		got := <-results
		if got.err != nil || got.task == nil {
			t.Errorf("competing request: %v", got.err)
			continue
		}
		if first == nil {
			first = got.task
		}
		if got.task.BackupID != first.BackupID {
			t.Error("requests for one pending backup returned different IDs")
		}
	}
	settings, err := s.HomeBackupSettings(t.Context(), u)
	if err != nil || first == nil || settings.LastAttemptAt == nil || !settings.LastAttemptAt.Equal(first.CreatedAt) {
		t.Fatalf("settings do not describe the created request: %+v %v", settings, err)
	}
}

func TestBackupQueueRequiresBoundLonghornHome(t *testing.T) {
	s := newStore(t)
	u := backupOwner(t, s, "first")
	for _, binding := range []struct{ backend, claim, volume string }{
		{"nfs", model.HomeClaim(u), "pv-home"},
		{"longhorn", "different", "pv-home"},
		{"longhorn", model.HomeClaim(u), ""},
	} {
		if _, err := s.Pool().Exec(t.Context(), `UPDATE homes SET backend_kind=$2,claim=$3,volume_name=$4
            WHERE coder_user_id=$1`, u, binding.backend, binding.claim, binding.volume); err != nil {
			t.Fatal(err)
		}
		if _, err := s.RequestHomeBackup(t.Context(), u, "manual", time.Now()); err == nil {
			t.Errorf("unsupported binding accepted: %+v", binding)
		}
	}
	items, err := s.ListHomeBackups(t.Context(), u)
	if err != nil || len(items) != 0 {
		t.Fatalf("unserviceable job leaked into queue: %d %v", len(items), err)
	}
}
