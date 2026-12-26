package store_test

import (
	"testing"

	"lab.internal/lab-policy/internal/model"
)

func TestRegisterTrainingTypes(t *testing.T) {
	x := training(t)
	x.sql("DELETE FROM gpu_types WHERE type_id=$1", model.TrainingGPU)
	x.check(x.st.RegisterTrainingTypes(x.ctx))
	for _, p := range model.TrainingProfiles() {
		device, err := x.st.GetGPUType(x.ctx, p.GPUTypeID)
		x.check(err)
		if !device.WholeCard || !device.Schedulable || device.CapacityKnown || device.Available != nil ||
			device.NodeSelectorsVerified || device.Total != nil || device.Tier != p.GPUTier ||
			device.ProductName != p.Product || device.NodeSelector["lab.example/gpu-model"] != p.NodeModel {
			t.Fatalf("incorrect initial hardware: %+v", device)
		}
	}

	x.observe([]int{1}, nil)
	x.sql("UPDATE gpu_types SET schedulable=false WHERE type_id=$1", model.TrainingGPU)
	x.check(x.st.RegisterTrainingTypes(x.ctx))
	g, err := x.st.GetGPUType(x.ctx, model.TrainingGPU)
	x.check(err)
	if g.Schedulable || !g.CapacityKnown || g.Total == nil || *g.Total != 2 || g.Available == nil || *g.Available != 1 {
		t.Fatalf("restart changed inventory or maintenance state: %+v", g)
	}
	x.sql("UPDATE gpu_types SET node_selector='{}'::jsonb WHERE type_id=$1", model.TrainingGPU)
	if err := x.st.RegisterTrainingTypes(x.ctx); err == nil {
		t.Fatal("selector drift should stop release")
	}
	g, err = x.st.GetGPUType(x.ctx, model.TrainingGPU)
	x.check(err)
	if g.Schedulable || len(g.NodeSelector) != 0 {
		t.Fatal("mismatch silently overwritten")
	}
}
