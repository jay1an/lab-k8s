package engine_test

import (
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

func TestR41FBaseCardAdmissionWithoutGrant(t *testing.T) {
	in := baseInput()
	in.TemplatePool = model.PoolGPUStandard
	in.Spec = model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	base := 1
	in.Account.Limits.GPUStandard = &base
	in.Grants = nil
	if d := engine.Evaluate(in); !d.Allow {
		t.Fatalf("base card without grant: %v", d.Err)
	}
	revoked := in.Now.Add(-time.Minute)
	in.Grants = []model.Grant{{ID: uuid.New(), SubjectID: in.Subject.CoderUserID, Pool: model.PoolGPUStandard,
		GPUScope: "tier", MaxSpec: model.Spec{GPUStandard: 1}, MaxUses: 10, MaxConcurrent: 1,
		ValidFrom: in.Now.Add(-time.Hour), ValidUntil: in.Now.Add(time.Hour), RevokedAt: &revoked}}
	if d := engine.Evaluate(in); !d.Allow {
		t.Fatalf("expired/revoked grant blocked base: %v", d.Err)
	}
}
