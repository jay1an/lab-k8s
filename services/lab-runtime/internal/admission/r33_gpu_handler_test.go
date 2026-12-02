package admission

import (
	"context"
	"encoding/json"
	"os/exec"
	"path/filepath"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

func r33GPUConstraints(t *testing.T) decision.Constraints {
	t.Helper()
	script := filepath.Join("..", "..", "..", "..", "deploy", "coder-pilot", "workspace", "tests", "fixtures", "gpu-admit-valid.sh")
	out, err := exec.Command("/bin/sh", script).Output()
	if err != nil {
		t.Fatalf("helper fixture: %v", err)
	}
	var result map[string]string
	if err := json.Unmarshal(out, &result); err != nil {
		t.Fatal(err)
	}
	var selector map[string]string
	if err := json.Unmarshal([]byte(result["gpu_node_selector_json"]), &selector); err != nil {
		t.Fatal(err)
	}
	return decision.Constraints{Strict: true, MaxCPU: 4000, MaxMemory: 16 << 30,
		MaxGPU: 1, Pools: []string{"gpu-standard"}, GPUModels: []string{"tesla-t4-16gb"},
		GPUTypeID: result["gpu_type_id"], GPUCount: 1, GPUVisibleMemoryBytes: 16106127360,
		GPUWholeCard: true, GPUNodeSelector: selector}
}

func TestR33GPUHandlerReview(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true, DecisionID: "gpu-dec",
		Constraints: r33GPUConstraints(t)}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	obj := deploymentObject()
	obj["spec"].(map[string]any)["template"].(map[string]any)["spec"] = gpuSpec()
	if resp := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner)); !resp.Allowed {
		t.Fatalf("single-T4 helper binding + Handler.Review rejected: %+v", resp.Status)
	}
	if provider.called != 1 {
		t.Fatalf("Policy not queried exactly once: %d", provider.called)
	}
	t.Run("wrong-count", func(t *testing.T) {
		c := r33GPUConstraints(t)
		c.GPUCount = 2
		p := &fakeProvider{verdict: decision.Decision{Allow: true, DecisionID: "bad-count", Constraints: c}}
		h, s := newHandler(t, p)
		defer s.Close()
		if r := h.Review(context.Background(), requestFor("Deployment", obj, provisioner)); r.Allowed {
			t.Fatal("count 2 binding accepted for a one-card pod")
		}
	})
	t.Run("wrong-model", func(t *testing.T) {
		c := r33GPUConstraints(t)
		c.GPUNodeSelector = map[string]string{"lab.example/gpu-model": "A100"}
		p := &fakeProvider{verdict: decision.Decision{Allow: true, DecisionID: "bad-model", Constraints: c}}
		h, s := newHandler(t, p)
		defer s.Close()
		if r := h.Review(context.Background(), requestFor("Deployment", obj, provisioner)); r.Allowed {
			t.Fatal("model A100 binding accepted for a T4 pod")
		}
	})
}
