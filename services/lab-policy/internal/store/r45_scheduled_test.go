package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func TestR45ScheduledBackupSnapshot(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.MustParse("11111111-1111-4111-8111-111111111111")
	if _, err := st.EnsureSubject(ctx, u, "r45s", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	volume := "pv-" + u.String()[:8]
	pvc := "pvc-" + u.String()[:8]
	if _, err := st.Pool().Exec(ctx, `UPDATE homes SET status='READY',volume_name=$2,init_pvc_uid=$3 WHERE coder_user_id=$1`, u, volume, pvc); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC().Truncate(time.Second)
	obs := now
	success := func() store.HomeBackupSnapshotInput {
		c := now.Add(-time.Minute)
		return store.HomeBackupSnapshotInput{OwnerID: u, RunID: "scheduled:lab-home-11111111111141118111111111111111:b1", JobName: "lab-home-11111111111141118111111111111111", PVCUID: pvc, Volume: volume, State: "success", ReasonCode: store.BackupReasonSuccess, ObservedAt: obs, CompletedAt: &c, BackupUID: "b1", BackupName: "backup-b1"}
	}
	x, accepted, err := st.RecordHomeBackupSnapshot(ctx, success())
	if err != nil || !accepted || x.LastSuccessAt == nil {
		t.Fatalf("success: %+v %v", x, err)
	}
	if _, accepted, err := st.RecordHomeBackupSnapshot(ctx, success()); err != nil || accepted {
		t.Fatalf("duplicate: accepted=%v err=%v", accepted, err)
	}
	older := success()
	older.ObservedAt = obs.Add(-time.Second)
	if _, _, err := st.RecordHomeBackupSnapshot(ctx, older); err == nil {
		t.Fatal("older accepted")
	}
	conflict := success()
	conflict.State = "failed"
	conflict.ReasonCode = store.BackupReasonFailed
	conflict.CompletedAt = nil
	if _, _, err := st.RecordHomeBackupSnapshot(ctx, conflict); err == nil {
		t.Fatal("same-time conflict accepted")
	}
	// A newer failed snapshot keeps the last confirmed success.
	failed := success()
	failed.ObservedAt = obs.Add(time.Minute)
	failed.State = "failed"
	failed.ReasonCode = store.BackupReasonFailed
	failed.CompletedAt = nil
	failed.BackupUID = ""
	failed.BackupName = ""
	failed.RunID = ""
	if x, _, err = st.RecordHomeBackupSnapshot(ctx, failed); err != nil || x.LastSuccessAt == nil {
		t.Fatalf("failed: %+v %v", x, err)
	}
	// Bad volume/pvc/init and future completion are rejected.
	for _, mut := range []func(*store.HomeBackupSnapshotInput){
		func(x *store.HomeBackupSnapshotInput) { x.Volume = "pv-other" },
		func(x *store.HomeBackupSnapshotInput) { x.PVCUID = "pvc-other" },
		func(x *store.HomeBackupSnapshotInput) {
			c := obs.Add(time.Minute)
			x.CompletedAt = &c
			x.ObservedAt = obs
		},
		func(x *store.HomeBackupSnapshotInput) {
			x.State = "no_new_data"
			x.ReasonCode = store.BackupReasonNoChange
			x.CompletedAt = nil
			x.BackupUID = ""
			x.BackupName = ""
		},
	} {
		in := success()
		mut(&in)
		if _, _, err := st.RecordHomeBackupSnapshot(ctx, in); err == nil {
			t.Fatalf("invalid accepted: %+v", in)
		}
	}
	// Unknown is a valid explicit snapshot and does not change success.
	unknown := success()
	unknown.ObservedAt = obs.Add(2 * time.Minute)
	unknown.State = "unknown"
	unknown.ReasonCode = store.BackupReasonUnknown
	unknown.CompletedAt = nil
	unknown.BackupUID = ""
	unknown.BackupName = ""
	unknown.RunID = ""
	if xx, _, err := st.RecordHomeBackupSnapshot(ctx, unknown); err != nil || xx.State != "unknown" {
		t.Fatalf("unknown: %+v %v", xx, err)
	}
	snap, _ := st.HomeBackupScheduled(ctx, u)
	if snap == nil || snap.State != "unknown" || snap.LastSuccessAt == nil {
		t.Fatalf("readback: %+v", snap)
	}
}
