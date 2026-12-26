package store_test

import (
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// An older workspace form requests a tier ceiling instead of extra cards.
// Its approval must respect the same ownership of GPU settings as EditServices.
func TestManagedApprovalKeepsStudentTraining(t *testing.T) {
	for _, mode := range []string{"single", "approval"} {
		t.Run(mode, func(t *testing.T) {
			x, admin := managedTraining(t, mode)
			in := store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard, GPUScope: "tier",
				Spec: model.Spec{GPUStandard: 1}, DurationSeconds: 3600, Reason: "legacy workspace", Now: x.now}
			req, _, err := x.st.CreateRequest(x.ctx, in)
			x.check(err)
			action := store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 1, Reason: "legacy approval",
				ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Now: x.now,
				GPULimitChange: &store.GPULimitChange{Pool: model.PoolGPUStandard, Expected: 0, Desired: 1}}
			_, _, err = x.st.ApproveRequest(x.ctx, action)
			var status *model.Error
			if !errors.As(err, &status) || status.Code != model.CodeConflict || status.Details["reason"] != "student_gpu_managed" {
				t.Errorf("expected a managed-student conflict, got %v", err)
			}
			stored, err := x.st.GetRequest(x.ctx, req.ID)
			x.check(err)
			if stored.Status != model.RequestPending || stored.GrantID != nil {
				t.Errorf("original application changed to %s", stored.Status)
			}
			account, err := x.st.GetAccount(x.ctx, x.owner)
			x.check(err)
			allowed, err := x.st.StudentTraining(x.ctx, x.owner)
			x.check(err)
			if *account.Limits.GPUStandard != 0 || !allowed {
				t.Fatalf("workspace limit %d training %v", *account.Limits.GPUStandard, allowed)
			}
		})
	}
}

func TestLegacyPartialApprovalPreservesGPUType(t *testing.T) {
	x := training(t)
	admin := uuid.New()
	x.check(x.st.BootstrapAdmin(x.ctx, admin, "legacy-admin"))
	x.sql(`UPDATE gpu_types SET total=2,available=2 WHERE type_id=$1`, model.TrainingGPU)
	req, _, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard, GPUScope: "type",
		Spec: model.Spec{GPUStandard: 2, GPUTypeID: model.TrainingGPU, CPUMillicores: 1000, MemoryBytes: 2 << 30}, DurationSeconds: 3600, Reason: "legacy two", Now: x.now})
	x.check(err)
	x.sql(`UPDATE gpu_types SET available=1 WHERE type_id=$1`, model.TrainingGPU)
	approval := store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 2, Reason: "requested",
		ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Now: x.now}
	if _, _, err := x.st.ApproveRequest(x.ctx, approval); err == nil {
		t.Fatal("approved a model without enough available cards")
	}
	approval.GPUCount = 1
	got, grant, err := x.st.ApproveRequest(x.ctx, approval)
	x.check(err)
	if got.Spec.GPUStandard != 2 || grant.MaxSpec.GPUStandard != 1 || grant.MaxSpec.GPUTypeID != model.TrainingGPU || grant.MaxSpec.MemoryBytes != 2<<30 {
		t.Fatal("expected original two cards and typed single-card approval", got.Spec, grant.MaxSpec)
	}
}
