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
	_, gpuTpl, _ := seedPools(t, st)
	admin := uuid.New()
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
	if _, err := st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	spec := model.Spec{GPUStandard: 1}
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

func TestR38CreationOptionsPersistOnEnvironmentVersion(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	env, err := st.CreateEnvironment(ctx, "r38-env", "CUDA", "cuda-dev", "", now)
	if err != nil {
		t.Fatal(err)
	}
	versionID := uuid.New()
	version, err := st.CreateEnvironmentVersion(ctx, env.EnvironmentID, model.EnvironmentVersion{
		VersionID: versionID, VersionLabel: "v1", Status: "published", ImageRef: "lab.local/gpu-dev@sha256:abc",
		CreationOptions: []model.CreationOption{{Pool: model.PoolGPUStandard, TemplateSlug: "lab-gpu-t4",
			GPUTypeIDs: []string{"tesla-t4-16gb"}, CoderEnvironmentValue: "gpu-t4-pytorch-r33"}}}, now)
	if err != nil {
		t.Fatal(err)
	}
	if len(version.CreationOptions) != 1 || version.CreationOptions[0].CoderEnvironmentValue != "gpu-t4-pytorch-r33" {
		t.Fatalf("create options: %+v", version.CreationOptions)
	}
	got, err := st.GetEnvironment(ctx, env.EnvironmentID, true)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.Versions) != 1 || len(got.Versions[0].CreationOptions) != 1 || got.Versions[0].CreationOptions[0].TemplateSlug != "lab-gpu-t4" {
		t.Fatalf("persisted options: %+v", got.Versions)
	}
}

func TestR38LegacyUntypedGrantKeepsStrictTypeScope(t *testing.T) {
	now := time.Now().UTC()
	u := uuid.New()
	g := model.Grant{ID: uuid.New(), SubjectID: u, Pool: model.PoolGPUStandard, GPUScope: "untyped",
		MaxSpec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1},
		MaxUses: 1, MaxConcurrent: 1, ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour)}
	ok, reason := g.Covers(u, model.PoolGPUStandard, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}, nil, now)
	if ok || reason != "grant_gpu_type_mismatch" {
		t.Fatalf("legacy untyped grant accepted a chosen type: ok=%v reason=%s", ok, reason)
	}
}
