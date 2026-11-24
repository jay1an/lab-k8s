package admission

import (
	"encoding/json"
	"os/exec"
	"path/filepath"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

// This test crosses the real process boundary of the helper contract: the
// fixture below emits the same string map an external data source would hand to
// Terraform, and the parsed values are fed to the same StaticViolations used by
// the webhook. It is not a hand-written Constraints fixture.
func TestGPUFictureOutputToFinalRules(t *testing.T) {
	script := filepath.Join("..", "..", "..", "..", "deploy", "coder-pilot", "workspace", "tests", "fixtures", "gpu-admit-valid.sh")
	out, err := exec.Command("/bin/sh", script).Output()
	if err != nil {
		t.Fatalf("run helper fixture: %v", err)
	}
	var result map[string]string
	if err := json.Unmarshal(out, &result); err != nil {
		t.Fatalf("parse external result: %v", err)
	}
	var selector map[string]string
	if err := json.Unmarshal([]byte(result["gpu_node_selector_json"]), &selector); err != nil {
		t.Fatalf("parse selector: %v", err)
	}
	if result["gpu_type_id"] == "" || result["gpu_whole_card"] != "true" || result["gpu_mixed_card_node"] != "false" {
		t.Fatalf("fixture must carry the trusted binding: %v", result)
	}

	spec := gpuSpec()
	model, _ := selector["lab.example/gpu-model"]
	spec["nodeSelector"].(map[string]any)["lab.example/gpu-model"] = model

	workload := parsePod(t, spec)
	base := decision.Constraints{Strict: true, MaxCPU: 8000, MaxMemory: 32 << 30, MaxGPU: 4,
		GPUModels: []string{"tesla-t4-16gb"}, GPUTypeID: result["gpu_type_id"], GPUCount: 1, GPUVisibleMemoryBytes: 16106127360,
		GPUWholeCard: true, GPUNodeSelector: selector}
	if violations := StaticViolations(workload, base); len(violations) > 0 {
		t.Fatalf("the helper output must produce a valid GPU pod: %v", violations)
	}

	wrong := base
	wrong.GPUNodeSelector = map[string]string{"lab.example/gpu-model": "A100"}
	if violations := StaticViolations(workload, wrong); len(violations) == 0 {
		t.Fatal("a conflicting trusted selector must be rejected")
	}
	conflict := base
	conflict.GPUCount = 2
	if violations := StaticViolations(workload, conflict); len(violations) == 0 {
		t.Fatal("a count conflict must be rejected")
	}
}
