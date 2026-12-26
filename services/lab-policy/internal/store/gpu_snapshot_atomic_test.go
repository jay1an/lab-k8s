package store_test

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/model"
)

// Simulate a failed proof update after a hardware refresh. No reader should
// ever see a new total with a previous selector decision, in either direction.
func TestGPUProofAndCapacityAreWrittenTogether(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL,capacity_known=false,
        node_selectors_verified=false,available=NULL WHERE type_id=$1`, model.TrainingGPU); err != nil {
		t.Fatal(err)
	}
	const name = "test_inventory_integrity"
	if _, err := st.Pool().Exec(ctx, `ALTER TABLE gpu_types ADD CONSTRAINT `+name+`
        CHECK (type_id <> 'tesla-t4-16gb' OR capacity_known=node_selectors_verified)`); err != nil {
		t.Fatal(err)
	}
	defer func() {
		if _, err := st.Pool().Exec(ctx, `ALTER TABLE gpu_types DROP CONSTRAINT `+name); err != nil {
			t.Fatal(err)
		}
	}()
	now := time.Now().UTC().Truncate(time.Second)
	labels, devs := r35Good(now, 2)
	for i, valid := range []bool{true, false, true} {
		if valid {
			labels["lab.example/gpu-model"] = "Tesla-T4"
		} else {
			delete(labels, "lab.example/gpu-model")
		}
		at := now.Add(time.Duration(i) * time.Minute)
		_, err := st.RefreshGPUFromSnapshot(ctx, r35Snapshot(at, labels, devs), at)
		if err != nil {
			t.Fatal(err)
		}
		g, err := st.GetGPUType(ctx, model.TrainingGPU)
		if err != nil || g.NodeSelectorsVerified != valid || g.CapacityKnown != valid || (g.Available != nil) != valid {
			t.Fatal(g, err)
		}
	}
}

func TestDuplicateHardwareCannotIncreaseCapacity(t *testing.T) {
	x := training(t)
	x.hardware(1)
	x.observe([]int{0, 0}, func(_ int, n map[string]any) {
		n["gpu_devices"].([]any)[0].(map[string]any)["uuid"] = "repeated-device"
	})
	m, err := x.st.GetGPUType(x.ctx, model.TrainingGPU)
	x.check(err)
	if m.NodeSelectorsVerified || m.Available != nil || m.CapacityKnown {
		t.Fatal("one GPU reported by two nodes counted twice")
	}
}

func TestBadActivityDoesNotAffectCapacity(t *testing.T) {
	x := training(t)
	x.hardware(1)
	x.observe([]int{1}, func(_ int, n map[string]any) {
		n["gpu_devices"].([]any)[0].(map[string]any)["utilization_percent"] = json.RawMessage(`{"invalid":true}`)
		n["gpu_assignment"] = "malformed"
	})
	x.capacity(1, 1)
}
