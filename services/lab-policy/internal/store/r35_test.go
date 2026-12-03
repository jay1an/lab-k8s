package store_test

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func r35Snapshot(now time.Time, labels map[string]string, devices []map[string]any) json.RawMessage {
	nodes := []any{map[string]any{"name": "lab-t4-01", "role": "compute", "labels": labels,
		"ready": true, "cordoned": false, "workspace_eligible": true,
		"physical_gpu_count": len(devices), "gpu_devices_complete": true,
		"allocated": map[string]any{"gpu_cards": 0}, "allocatable": map[string]any{"gpu_cards": len(devices)},
		"gpu_devices": devices}}
	raw, _ := json.Marshal(map[string]any{"sources": map[string]any{
		"inventory":   map[string]any{"status": "fresh", "observed_at": now, "fresh_until": now.Add(5 * time.Minute)},
		"allocations": map[string]any{"status": "fresh", "observed_at": now, "fresh_until": now.Add(5 * time.Minute)}},
		"nodes": nodes})
	return raw
}

func r35Good(now time.Time, n int) (map[string]string, []map[string]any) {
	labels := map[string]string{"lab.example/role": "compute", "lab.example/gpu-model": "Tesla-T4"}
	var devs []map[string]any
	for i := 0; i < n; i++ {
		devs = append(devs, map[string]any{"model": "Tesla T4", "uuid": uuid.NewString(), "memory_total_bytes": int64(16106127360)})
	}
	return labels, devs
}

func TestR35TrustedGPUNodeVerification(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL`); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 4)
	out, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now)
	if err != nil {
		t.Fatal(err)
	}
	g := out["tesla-t4-16gb"]
	if g == nil || g.Total == nil || *g.Total != 4 || g.Available == nil || *g.Available != 4 || !g.NodeSelectorsVerified {
		t.Fatalf("verified snapshot: %+v", g)
	}
	// Missing/mismatched node label makes new allocation unavailable.
	for _, bad := range []map[string]string{{"lab.example/role": "compute"}, {"lab.example/role": "compute", "lab.example/gpu-model": "RTX"}} {
		next := now.Add(time.Minute)
		labels, devs := r35Good(next, 4)
		if bad != nil {
			labels = bad
		}
		if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(next, labels, devs), next); err != nil {
			t.Fatal(err)
		}
		g, _ = st.GetGPUType(ctx, "tesla-t4-16gb")
		if g.CapacityKnown || g.Available != nil || g.NodeSelectorsVerified {
			t.Fatalf("bad labels accepted: %+v", g)
		}
	}
	// Mixed/unknown cards make the node unusable.
	next := now.Add(2 * time.Minute)
	labels, devs = r35Good(next, 3)
	devs = append(devs, map[string]any{"model": "RTX 4090", "uuid": uuid.NewString(), "memory_total_bytes": int64(25769803776)})
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(next, labels, devs), next); err != nil {
		t.Fatal(err)
	}
	g, _ = st.GetGPUType(ctx, "tesla-t4-16gb")
	if g.CapacityKnown || g.Available != nil || g.NodeSelectorsVerified {
		t.Fatalf("mixed node accepted: %+v", g)
	}
}

func TestR35MismatchPreservesExistingReservation(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL`); err != nil {
		t.Fatal(err)
	}
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r35-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 1)
	out0, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now)
	if err != nil {
		t.Fatal(err)
	}
	if out0["tesla-t4-16gb"] == nil || !out0["tesla-t4-16gb"].NodeSelectorsVerified {
		t.Fatalf("initial refresh not verified: %+v", out0)
	}
	u := gpuUserWithGrant(t, st, admin, gpuTpl, "tesla-t4-16gb")
	res, d := admitFull(t, st, u, uuid.New(), gpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}, uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	next := now.Add(time.Minute)
	bad, badDevs := r35Good(next, 1)
	bad["lab.example/gpu-model"] = "RTX"
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(next, bad, badDevs), next); err != nil {
		t.Fatal(err)
	}
	got, err := st.GetReservation(ctx, res.ID)
	if err != nil || got.State == "RELEASED" {
		t.Fatalf("existing reservation changed: %+v %v", got, err)
	}
}

func TestR35TemporaryGrantAllowsExactlyOneT4(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL`); err != nil {
		t.Fatal(err)
	}
	admin, gpuTpl := uuid.New(), uuid.UUID{}
	_, gpuTpl, _ = seedPools(t, st)
	if _, err := st.EnsureSubject(ctx, admin, "r35-once-admin", ""); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 1)
	if _, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(now, labels, devs), now); err != nil {
		t.Fatal(err)
	}
	u := gpuUserWithGrant(t, st, admin, gpuTpl, "tesla-t4-16gb")
	gpu := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "tesla-t4-16gb"}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); !d.Allow {
		t.Fatalf("first T4 denied: %v", d.Err)
	}
	if _, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpu, uuid.New(), "create"); d.Allow {
		t.Fatal("second T4 admitted with one card")
	}
	// The existing CPU path is unchanged.
	cpuTpl, _, _ := seedPools(t, st)
	cpuUser := uuid.New()
	if _, err := st.EnsureSubject(ctx, cpuUser, "r35-cpu", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, cpuUser)
	if _, d := admitFull(t, st, cpuUser, uuid.New(), cpuTpl, model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, uuid.New(), "create"); !d.Allow {
		t.Fatalf("CPU admission denied: %v", d.Err)
	}
}
