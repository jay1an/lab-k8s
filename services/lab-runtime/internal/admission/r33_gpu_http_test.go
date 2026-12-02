package admission

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

func r33DecisionPayload() map[string]any {
	return map[string]any{
		"allow": true, "decision_id": "r33-http-decision",
		"constraints": map[string]any{
			"volume_claims":        []string{"home-alice", "models"},
			"public_volume_claims": []string{"models"},
			"home_claim":           "home-alice", "home_uid": 10001, "home_gid": 10001,
			"pools":              []string{"gpu-standard"},
			"max_cpu_millicores": 1000, "max_memory_bytes": 2 << 30, "max_gpu": 1,
			"gpu_type_id": "tesla-t4-16gb", "gpu_models": []string{"tesla-t4-16gb"}, "gpu_count": 1,
			"gpu_node_selector":        map[string]string{"lab.example/gpu-model": "Tesla-T4"},
			"gpu_visible_memory_bytes": 16106127360,
			"gpu_whole_card":           true, "gpu_mixed_card_node": false,
		},
	}
}

func r33GPUHTTPProvider(t *testing.T, mutate func(map[string]any)) decision.Provider {
	t.Helper()
	payload := r33DecisionPayload()
	if mutate != nil {
		mutate(payload)
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/internal/v1/admission/decide" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(payload)
	}))
	t.Cleanup(server.Close)
	return decision.StrictProvider{Inner: decision.HTTPProvider{BaseURL: server.URL, Token: "synthetic"}}
}

func r33HTTPGPUSpec() map[string]any {
	spec := gpuSpec()
	container := spec["containers"].([]any)[0].(map[string]any)
	container["resources"] = map[string]any{
		"requests": map[string]any{"cpu": "1", "memory": "2Gi"},
		"limits":   map[string]any{"cpu": "1", "memory": "2Gi", "nvidia.com/gpu": "1"},
	}
	container["volumeMounts"] = []any{
		map[string]any{"name": "home", "mountPath": "/home/alice"},
		map[string]any{"name": "models", "mountPath": "/models", "readOnly": true},
	}
	spec["volumes"] = []any{
		map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-alice"}},
		map[string]any{"name": "models", "persistentVolumeClaim": map[string]any{"claimName": "models", "readOnly": true}},
	}
	spec["securityContext"].(map[string]any)["runAsGroup"] = int64(10001)
	return spec
}

func TestR33GPUHTTPProviderToFullHandler(t *testing.T) {
	provider := r33GPUHTTPProvider(t, nil)
	handler, server := newHandler(t, provider)
	defer server.Close()
	obj := deploymentObject()
	obj["spec"].(map[string]any)["template"].(map[string]any)["spec"] = r33HTTPGPUSpec()
	if resp := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner)); !resp.Allowed {
		t.Fatalf("HTTPProvider/StrictProvider GPU decision rejected: %+v", resp.Status)
	}
	for name, mutate := range map[string]func(map[string]any){
		"wrong-count": func(p map[string]any) { p["constraints"].(map[string]any)["gpu_count"] = 2 },
		"wrong-model": func(p map[string]any) {
			p["constraints"].(map[string]any)["gpu_node_selector"] = map[string]string{"lab.example/gpu-model": "A100"}
		},
	} {
		t.Run(name, func(t *testing.T) {
			h, s := newHandler(t, r33GPUHTTPProvider(t, mutate))
			defer s.Close()
			if got := h.Review(context.Background(), requestFor("Deployment", obj, provisioner)); got.Allowed {
				t.Fatalf("forged %s decision allowed", name)
			}
		})
	}
}
