package admission

import (
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

func TestIndependentWorkspaceRuntimeClass(t *testing.T) {
	spec := gpuSpec()
	spec["runtimeClassName"] = "lab-nvidia-workspace"
	c := decision.Constraints{Strict: true, MaxCPU: 8000, MaxMemory: 32 << 30, MaxGPU: 1,
		GPUModels: []string{"tesla-t4-16gb"}, GPUTypeID: "tesla-t4-16gb", GPUCount: 1,
		GPUVisibleMemoryBytes: 16106127360, GPUWholeCard: true,
		GPUNodeSelector: map[string]string{"lab.example/gpu-model": "Tesla-T4"}, Pools: []string{"gpu-standard"}}
	if got := StaticViolations(parsePod(t, spec), c); len(got) != 0 {
		t.Fatalf("independent lab-nvidia-workspace runtime class rejected: %v", got)
	}
	spec["runtimeClassName"] = "nvidia"
	if got := StaticViolations(parsePod(t, spec), c); len(got) != 0 {
		t.Fatalf("existing nvidia handler compatibility rejected: %v", got)
	}
	spec["runtimeClassName"] = "untrusted-runtime"
	if got := StaticViolations(parsePod(t, spec), c); len(got) == 0 {
		t.Fatal("unknown runtime class accepted")
	}
}
