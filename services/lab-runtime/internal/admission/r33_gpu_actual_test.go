package admission

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

func r33ActualPayload(t *testing.T) map[string]any {
	t.Helper()
	path := os.Getenv("R33_ACTUAL_DECISION")
	if path == "" {
		path = filepath.Join("..", "..", "..", "..", "deploy", "candidate-artifacts", "r33-gpu-pilot", "w2-actual-decide.json")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var payload map[string]any
	if err := json.Unmarshal(raw, &payload); err != nil {
		t.Fatal(err)
	}
	// The W2 JSON is real; only the synthetic Kubernetes API's Home name is
	// substituted so the same complete Handler.Review fixture can run.
	constraints := payload["constraints"].(map[string]any)
	constraints["home_claim"] = "home-alice"
	constraints["volume_claims"] = []string{"home-alice"}
	constraints["home_uid"] = float64(10001)
	constraints["home_gid"] = float64(10001)
	return payload
}

func r33ActualProvider(t *testing.T, mutate func(map[string]any)) decision.Provider {
	t.Helper()
	payload := r33ActualPayload(t)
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

func TestR33ActualW2DecisionThroughFullHandler(t *testing.T) {
	handler, server := newHandler(t, r33ActualProvider(t, nil))
	defer server.Close()
	obj := deploymentObject()
	spec := r33HTTPGPUSpec()
	spec["volumes"] = []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-alice"}}}
	spec["containers"].([]any)[0].(map[string]any)["volumeMounts"] = []any{map[string]any{"name": "home", "mountPath": "/home/alice"}}
	obj["spec"].(map[string]any)["template"].(map[string]any)["spec"] = spec
	if resp := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner)); !resp.Allowed {
		t.Fatalf("real W2 decide response rejected by Handler.Review: %+v", resp.Status)
	}
	for name, mutate := range map[string]func(map[string]any){
		"wrong-count": func(p map[string]any) {
			p["constraints"].(map[string]any)["gpu_count"] = float64(2)
		},
		"wrong-model": func(p map[string]any) {
			p["constraints"].(map[string]any)["gpu_node_selector"] = map[string]string{"lab.example/gpu-model": "A100"}
		},
	} {
		t.Run(name, func(t *testing.T) {
			h, s := newHandler(t, r33ActualProvider(t, mutate))
			defer s.Close()
			if got := h.Review(context.Background(), requestFor("Deployment", obj, provisioner)); got.Allowed {
				t.Fatalf("forged actual-decision %s allowed", name)
			}
		})
	}
}
