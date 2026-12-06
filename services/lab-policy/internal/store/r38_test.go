package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR38TierGrantAndTypeSpecificCompatibility(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	admin := uuid.New()
	_, gpuTpl, _ := seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r38-admin", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `INSERT INTO gpu_types
		(type_id,vendor,product_name,memory_bytes,nominal_memory_bytes,visible_memory_bytes,tier,whole_card,
		 schedulable,capacity_known,node_selectors_verified,total,available,node_selector,observed_at)
		VALUES ('r38-premium','NVIDIA','Premium Test',25769803776,25769803776,25769803776,'premium',true,true,true,true,1,1,'{}'::jsonb,now())
		ON CONFLICT (type_id) DO UPDATE SET tier='premium',capacity_known=true,total=1,available=1,node_selectors_verified=true,observed_at=now()`); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET capacity_known=true,total=1,available=1,node_selectors_verified=true,observed_at=now() WHERE type_id='tesla-t4-16gb'`); err != nil {
		t.Fatal(err)
	}
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "r38-tier", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1}
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard,
		Spec: spec, GPUScope: "tier", DurationSeconds: 3600, Reason: "tier", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	if _, grant, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "ok", Now: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	} else if grant.GPUTier != "standard" || grant.MaxSpec.GPUTypeID != "" {
		t.Fatalf("tier grant: %+v", grant)
	}
	ws := uuid.New()
	res, d := admitFull(t, st, u, ws, gpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}, uuid.New(), "create")
	if !d.Allow {
		t.Fatalf("tier grant rejected standard type: %v", d.Err)
	}
	if res.GrantID == nil {
		t.Fatal("tier grant not attached")
	}
	// Cross-tier type is rejected even with a standard tier grant.
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "r38-premium"}, uuid.New(), "create"); d.Allow {
		t.Fatal("cross-tier GPU type accepted")
	}
	// A tier grant does not raise CPU/RAM headroom.
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, model.Spec{CPUMillicores: 999999, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}, uuid.New(), "create"); d.Allow {
		t.Fatal("tier grant raised CPU headroom")
	}
	_ = ctx
}
