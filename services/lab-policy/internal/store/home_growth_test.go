package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

// A queued job has no workspace reservation. It still owns references to Home
// and must see the same disk for preparation, execution and cleanup.
func TestHomeGrowthGuardsBothAdminPaths(t *testing.T) {
	ctx := context.Background()
	st := newStore(t)
	u := storageUserWithBudget(t, st)
	now := time.Now().UTC()
	const gib = int64(1 << 30)
	readyStorageHome(t, st, u, 10*gib, gib, now)
	exec := func(query string, args ...any) {
		t.Helper()
		if _, err := st.Pool().Exec(ctx, query, args...); err != nil {
			t.Fatal(err)
		}
	}
	exec(`UPDATE homes SET backend_kind='longhorn', enforce='longhorn' WHERE coder_user_id=$1`, u)
	reject := func(target int64) {
		t.Helper()
		if err := patchHome(t, st, u, &target, now); err == nil {
			t.Fatal("accepted unsafe budget patch")
		}
		if _, err := st.RequestHomeProvisionKind(ctx, u, u, &target, "longhorn", now); err == nil {
			t.Fatal("accepted unsafe direct request")
		}
	}
	reject(9 * gib)
	exec(`INSERT INTO training_jobs(id,owner_id,request_key,spec,status,posix_uid,volume_name,created_at,updated_at)
	    VALUES ($1,$2,$3,'{}','queued',205010,'volume',$4,$4)`, uuid.New(), u, uuid.New(), now)
	reject(12 * gib)
	if claim, err := st.ClaimStorageTaskKind(ctx, "test", "longhorn", now); err != nil || claim != nil {
		t.Fatalf("unsafe task: %+v %v", claim, err)
	}
	exec(`UPDATE training_jobs SET status='cancelled',finished_at=$2 WHERE owner_id=$1`, u, now)
	first := 12 * gib
	h, err := st.RequestHomeProvisionKind(ctx, u, u, &first, "longhorn", now)
	if err != nil || h.Status != model.HomeProvisioning || h.ProvisionTaskID == nil {
		t.Fatalf("provision: %+v %v", h, err)
	}
	task := *h.ProvisionTaskID
	acct, err := st.GetAccount(ctx, u)
	if err != nil || acct.Limits.HomeBytes == nil || *acct.Limits.HomeBytes != first {
		t.Fatal("stale target")
	}
	reject(11 * gib)
	next := 13 * gib
	if err := patchHome(t, st, u, &next, now); err != nil {
		t.Fatal(err)
	}
	h, err = st.GetHome(ctx, u)
	if err != nil || h.RequestedBytes == nil || *h.RequestedBytes != next ||
		h.HardLimitBytes == nil || *h.HardLimitBytes != 10*gib || *h.ProvisionTaskID != task {
		t.Fatalf("pending evidence: %+v %v", h, err)
	}
	reject(12 * gib)
	claim, err := st.ClaimStorageTaskKind(ctx, "test", "longhorn", now)
	if err != nil || claim == nil || claim.TaskID != task || claim.QuotaBytes != next {
		t.Fatalf("claim: %+v %v", claim, err)
	}
	reject(14 * gib)
}
