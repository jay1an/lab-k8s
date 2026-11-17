package store_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/model"
)

func TestHomePendingTargetUpdateThenClaim(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	storageReadyNamespace(t, st, u, now)
	if _, err := st.RequestHomeProvision(context.Background(), u, u, nil, now); err != nil {
		t.Fatal(err)
	}
	target := int64(64 << 20)
	if err := patchHome(t, st, u, &target, now.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	task, err := st.ClaimStorageTask(context.Background(), "worker-1", now.Add(2*time.Second))
	if err != nil || task == nil {
		t.Fatalf("claim: %v %v", task, err)
	}
	if task.QuotaBytes != target || task.Operation != "provision" || task.PreviousQuotaBytes != nil {
		t.Fatalf("pending update not applied: %+v", task)
	}
	home, _ := st.GetHome(context.Background(), u)
	if home.HardLimitBytes != nil {
		t.Fatalf("initial target leaked into confirmed quota: %+v", home)
	}
}

func TestHomeResizeConcurrentSameTargetCreatesOneTask(t *testing.T) {
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	readyStorageHome(t, st, u, 32<<20, 1<<20, now)
	target := int64(64 << 20)
	var wg sync.WaitGroup
	errs := make([]error, 2)
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			errs[i] = patchHome(t, st, u, &target, now.Add(3*time.Second))
		}(i)
	}
	wg.Wait()
	for _, err := range errs {
		if err != nil {
			t.Fatalf("concurrent patch failed: %v", err)
		}
	}
	var count int
	if err := st.Pool().QueryRow(context.Background(), `SELECT count(*) FROM storage_tasks
		WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED')`, u).Scan(&count); err != nil {
		t.Fatal(err)
	}
	if count != 1 {
		t.Fatalf("concurrent same target created %d open tasks", count)
	}
	home, _ := st.GetHome(context.Background(), u)
	if home.Status != model.HomeProvisioning {
		t.Fatalf("home status = %s", home.Status)
	}
}
