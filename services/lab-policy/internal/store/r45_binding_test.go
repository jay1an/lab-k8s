package store_test

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func TestR45BindingSwitchHidesOldSnapshot(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r45b", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	oldPV, oldPVC := "pv-old", "pvc-old"
	if _, err := st.Pool().Exec(ctx, `UPDATE homes SET status='READY',volume_name=$2,init_pvc_uid=$3 WHERE coder_user_id=$1`, u, oldPV, oldPVC); err != nil {
		t.Fatal(err)
	}
	job := "lab-home-" + strings.ReplaceAll(u.String(), "-", "")
	now := time.Now().UTC().Truncate(time.Second)
	done := now.Add(-time.Minute)
	if _, _, err := st.RecordHomeBackupSnapshot(ctx, store.HomeBackupSnapshotInput{OwnerID: u, RunID: "scheduled:" + job + ":b1", JobName: job, PVCUID: oldPVC, Volume: oldPV, State: "success", ReasonCode: store.BackupReasonSuccess, ObservedAt: now, CompletedAt: &done, BackupUID: "b1", BackupName: "backup-b1"}); err != nil {
		t.Fatal(err)
	}
	if x, _ := st.HomeBackupScheduled(ctx, u); x == nil {
		t.Fatal("baseline missing")
	}
	for _, change := range []struct{ pv, pvc string }{{"pv-old", "pvc-new"}, {"pv-new", "pvc-new"}} {
		if _, err := st.Pool().Exec(ctx, `UPDATE homes SET volume_name=$2,init_pvc_uid=$3 WHERE coder_user_id=$1`, u, change.pv, change.pvc); err != nil {
			t.Fatal(err)
		}
		if x, _ := st.HomeBackupScheduled(ctx, u); x != nil {
			t.Fatalf("old snapshot visible after %+v: %+v", change, x)
		}
	}
}
