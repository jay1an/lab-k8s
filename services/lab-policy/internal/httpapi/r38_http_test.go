package httpapi_test

import (
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR38TierRequestAndTypeCatalogAggregates(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	if _, err := e.st.EnsureSubject(t.Context(), u, "r38-api", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, u)
	tok := e.login(t, coder.User{ID: u, Username: "r38-api", Status: "active"})
	code, body := e.userDo(t, "POST", "/api/v2/lab/platform/requests", tok, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "duration_seconds": 3600, "reason": "tier",
		"spec": map[string]any{"cpu_millicores": 1000, "memory_bytes": 1 << 30},
	})
	if code != http.StatusCreated {
		t.Fatalf("tier request: %d %s", code, body)
	}
	var req struct {
		GPUTier string `json:"gpu_tier"`
		Spec    struct {
			GPUTypeID   string `json:"gpu_type_id"`
			GPUStandard int    `json:"gpu_standard"`
		} `json:"spec"`
	}
	if err := json.Unmarshal(body, &req); err != nil {
		t.Fatal(err)
	}
	if req.GPUTier != "standard" {
		t.Fatalf("tier response: %s", body)
	}
	if req.Spec.GPUTypeID != "" || req.Spec.GPUStandard != 1 {
		t.Fatalf("tier spec: %s", body)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/gpu-types", tok, nil)
	if code != 200 {
		t.Fatalf("gpu-types: %d %s", code, body)
	}
	var out struct {
		Tiers map[string]struct {
			RegisteredTypes int  `json:"registered_types"`
			CapacityKnown   bool `json:"capacity_known"`
		} `json:"tiers"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}
	if out.Tiers["standard"].RegisteredTypes < 1 || out.Tiers["premium"].RegisteredTypes < 0 {
		t.Fatalf("tier aggregate: %s", body)
	}
}
