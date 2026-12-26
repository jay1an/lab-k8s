package store_test

import (
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestPendingRequestsHaveIndependentUses(t *testing.T) {
	x, _ := managedTraining(t, "approval")
	x.sql(`UPDATE gpu_types SET total=4,available=0`)
	type outcome struct {
		input   store.CreateRequestInput
		request *model.AccessRequest
		created bool
		err     error
	}
	// Several tabs ask for one or two cards and different durations. All
	// workspace scopes share one decision. Training gets its own decision.
	const n = 12
	rows := make([]outcome, n)
	start := make(chan struct{})
	var wg sync.WaitGroup
	for i := range rows {
		in := store.CreateRequestInput{
			SubjectID: x.owner, Pool: model.PoolGPUStandard, Now: x.now,
			DurationSeconds: int64(1800 + i), Spec: model.Spec{GPUStandard: 1 + i%2},
			GPUScope: []string{"tier", "tier_extra", model.TrainingGrant}[i%3], Reason: "复现实验",
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			<-start
			record, created, err := x.st.CreateRequest(x.ctx, in)
			rows[i] = outcome{in, record, created, err}
		}()
	}
	close(start)
	wg.Wait()
	ids := map[bool]uuid.UUID{}
	created := map[bool]int{}
	for _, row := range rows {
		x.check(row.err)
		job := row.input.GPUScope == model.TrainingGrant
		if (row.request.GPUScope == model.TrainingGrant) != job {
			t.Fatalf("%s returned %s", row.input.GPUScope, row.request.GPUScope)
		}
		if id, found := ids[job]; found && id != row.request.ID {
			t.Fatal("duplicate pending applications for the same use")
		}
		ids[job] = row.request.ID
		if row.created {
			created[job]++
		}
	}
	if ids[true] == ids[false] || created[true] != 1 || created[false] != 1 {
		t.Fatalf("expected two distinct pending requests, created %v", created)
	}
	_, err := x.st.CancelRequest(x.ctx, ids[true], x.owner, "已修改", x.now)
	x.check(err)
	next, fresh, err := x.st.CreateRequest(x.ctx, rows[2].input)
	x.check(err)
	if !fresh || next.ID == ids[true] || next.ID == ids[false] {
		t.Fatal("the previous cancellation did not free just the task application")
	}
	same, fresh, err := x.st.CreateRequest(x.ctx, rows[1].input)
	x.check(err)
	if fresh || same.ID != ids[false] {
		t.Fatal("changing the training request affected workspace approval")
	}
}

func TestExtraCapacityAndPermanentLimit(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	x.sql(`UPDATE gpu_types SET total=4,available=0 WHERE tier='standard'`)
	x.sql(`UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1`, x.owner)
	in := store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard, Now: x.now,
		Spec: model.Spec{GPUStandard: 4}, DurationSeconds: 3600, GPUScope: "tier_extra", Reason: "extra"}
	if _, _, err := x.st.CreateRequest(x.ctx, in); err == nil {
		t.Fatal("allowed five cards on a four-card pool")
	}
	in.Spec.GPUStandard = 3
	req, fresh, err := x.st.CreateRequest(x.ctx, in)
	x.check(err)
	if !fresh {
		t.Fatal("busy cards blocked a future request")
	}
	check := store.ApproveInput{ActorID: admin, RequestID: req.ID, Now: x.now, ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Reason: "reviewed"}
	// Re-read capacity and budget on approval, not from the student's page.
	x.sql(`UPDATE gpu_types SET total=3 WHERE tier='standard'`)
	if _, _, err := x.st.ApproveRequest(x.ctx, check); err == nil {
		t.Fatal("inventory changed after request")
	}
	check.GPUCount = 2
	if _, _, err := x.st.ApproveRequest(x.ctx, check); err != nil {
		t.Fatal(err)
	}
}

func TestExtraRequestWithIncompleteInventory(t *testing.T) {
	x, _ := managedTraining(t, "approval")
	x.sql(`UPDATE gpu_types SET total=NULL,available=NULL,capacity_known=false WHERE tier='standard'`)
	_, created, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{SubjectID: x.owner, GPUScope: "tier_extra",
		Spec: model.Spec{GPUStandard: 2}, Pool: model.PoolGPUStandard, DurationSeconds: 3600, Reason: "future", Now: x.now})
	x.check(err)
	if !created {
		t.Fatal("incomplete capacity treated as zero")
	}
}

func TestTemporaryApprovalCannotChangeBase(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	req, _, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard, Now: x.now,
		Spec: model.Spec{GPUStandard: 1}, DurationSeconds: 3600, GPUScope: "tier_extra", Reason: "temporary"})
	x.check(err)
	check := store.ApproveInput{ActorID: admin, RequestID: req.ID, Now: x.now, ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Reason: "reviewed",
		GPULimitChange: &store.GPULimitChange{Pool: model.PoolGPUStandard, Expected: 0, Desired: 1}}
	if _, _, err := x.st.ApproveRequest(x.ctx, check); err == nil {
		t.Fatal("temporary approval also raised the permanent budget")
	}
	check.GPULimitChange = nil
	_, _, err = x.st.ApproveRequest(x.ctx, check)
	x.check(err)
}
