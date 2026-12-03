package params

import "testing"

func pairs(values map[string]string) []struct{ Name, Value string } {
	out := make([]struct{ Name, Value string }, 0, len(values))
	for k, v := range values { out = append(out, struct{ Name, Value string }{k, v}) }
	return out
}

func TestR35PilotBuildParameters(t *testing.T) {
	spec, err := Spec(pairs(map[string]string{"cpu": "1", "memory": "2", "gpu_count": "1", "gpu_type_id": "tesla-t4-16gb", "scratch_gib": "0"}))
	if err != nil || spec.CPUMillicores != 1000 || spec.MemoryBytes != 2<<30 || spec.GPUStandard != 1 || spec.GPUTypeID != "tesla-t4-16gb" {
		t.Fatalf("approved T4 parameters: %+v %v", spec, err)
	}
	spec, err = Spec(pairs(map[string]string{"cpu": "1", "memory": "2", "gpu_count": "0", "gpu_type_id": "rtx-4090-24gb"}))
	if err != nil || spec.GPUStandard != 0 || spec.GPUTypeID != "" {
		t.Fatalf("zero-card build must stay CPU: %+v %v", spec, err)
	}
}
