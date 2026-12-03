package store_test

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
)

func TestGPURefreshFromResourcesSnapshotAndBootstrapProfile(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	if _, err := st.Pool().Exec(ctx, "UPDATE gpu_types SET observed_at=NULL"); err != nil {
		t.Fatal(err)
	}
	raw := json.RawMessage(`{"sources":{"inventory":{"status":"fresh","observed_at":"` + now.Format(time.RFC3339) + `","fresh_until":"` + now.Add(5*time.Minute).Format(time.RFC3339) + `"},"allocations":{"status":"fresh","observed_at":"` + now.Format(time.RFC3339) + `","fresh_until":"` + now.Add(5*time.Minute).Format(time.RFC3339) + `"}},"nodes":[{"name":"lab-t4-01","role":"compute","labels":{"lab.example/role":"compute","lab.example/gpu-model":"Tesla-T4"},"ready":true,"cordoned":false,"workspace_eligible":true,"physical_gpu_count":2,"gpu_devices_complete":true,"allocated":{"gpu_cards":0},"allocatable":{"gpu_cards":2},"gpu_devices":[{"model":"Tesla T4","uuid":"GPU-1","memory_total_bytes":16106127360},{"model":"Tesla T4","uuid":"GPU-2","memory_total_bytes":16106127360}]}]}`)
	out, err := st.RefreshGPUFromSnapshot(ctx, raw, now)
	if err != nil {
		t.Fatal(err)
	}
	gt := out["tesla-t4-16gb"]
	if gt == nil || gt.Total == nil || *gt.Total != 2 || gt.Available == nil || *gt.Available != 2 {
		t.Fatalf("snapshot refresh = %+v", gt)
	}
	// Non-fresh source keeps the previous known observation unchanged.
	stale := json.RawMessage(`{"sources":{"inventory":{"status":"stale"},"allocations":{"status":"stale"}},"nodes":[]}`)
	if _, err := st.RefreshGPUFromSnapshot(ctx, stale, now); err != nil {
		t.Fatal(err)
	}
	gt, _ = st.GetGPUType(ctx, "tesla-t4-16gb")
	if gt.CapacityKnown || gt.Available != nil {
		t.Fatal("stale snapshot still allows new GPU allocation")
	}
	// Bootstrap must not overwrite an existing subject profile.
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "real-name", "Real"); err != nil {
		t.Fatal(err)
	}
	if err := st.BootstrapAdmin(ctx, u, "bootstrap-admin"); err != nil {
		t.Fatal(err)
	}
	sub, err := st.GetSubject(ctx, u)
	if err != nil || sub.Username != "real-name" || sub.DisplayName != "Real" {
		t.Fatalf("bootstrap overwrote profile: %+v %v", sub, err)
	}
}
