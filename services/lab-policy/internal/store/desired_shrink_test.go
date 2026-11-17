package store_test

import (
	"context"
	"testing"
	"time"
)

func TestDesiredHomeStorageKeepsOldActualDuringShrink(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 64<<20, 8<<20, now)
	ds, err := st.DesiredStateSnapshot(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if ds.Users[0].Quota.HomeStorageBytes != 64<<20 {
		t.Fatalf("initial desired = %d", ds.Users[0].Quota.HomeStorageBytes)
	}
	target := int64(16 << 20)
	if err := patchHome(t, st, u, &target, now.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	ds, err = st.DesiredStateSnapshot(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if ds.Users[0].Quota.HomeStorageBytes != 64<<20 {
		t.Fatalf("desired during shrink = %d, want old actual 64MiB", ds.Users[0].Quota.HomeStorageBytes)
	}
	task, _ := st.ClaimStorageTask(context.Background(), "worker-1", now.Add(2*time.Second))
	report := storageReport(u, task.TaskID, task.Attempt, task.LeaseID, homeVolume(u), "READY")
	report.HardLimitBytes = &target
	used := int64(8 << 20)
	report.UsedBytes = &used
	if _, err := st.ReportStorageTask(context.Background(), task.TaskID, report, now.Add(3*time.Second)); err != nil {
		t.Fatal(err)
	}
	ds, err = st.DesiredStateSnapshot(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if ds.Users[0].Quota.HomeStorageBytes != target {
		t.Fatalf("desired after shrink = %d, want %d", ds.Users[0].Quota.HomeStorageBytes, target)
	}
}
