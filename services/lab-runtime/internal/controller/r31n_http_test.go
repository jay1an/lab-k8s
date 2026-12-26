package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestPublicClaimsFromPolicyJSONToQuota(t *testing.T) {
	body := map[string]any{
		"api_version": "lab.internal/v1", "kind": "DesiredState", "version": 1, "revision": 4,
		"generated_at": "2026-11-14T00:00:00Z",
		"provisioner":  map[string]any{"namespace": "lab-coder-official", "service_account": "coder"},
		"coder":        map[string]any{"namespace": "lab-coder-official", "service_port": 18443},
		"users": []any{map[string]any{
			"user_id": testUser, "username": "alice", "status": "active", "tier": "basic",
			"namespace": testNS, "owner_label": testUser, "revision": 1,
			"quota": map[string]any{"cpu_millicores": 1000, "memory_bytes": 1 << 30,
				"home_storage_bytes": 1 << 30, "pods": 1},
			"home":                 map[string]any{"claim": policy.HomeClaimFor(testUser), "ready": true},
			"public_volume_claims": []string{"models", "datasets"},
		}},
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/internal/v1/runtime/desired-state" {
			http.NotFound(w, r)
			return
		}
		_ = json.NewEncoder(w).Encode(body)
	}))
	defer server.Close()
	client := policy.New(server.URL, "test")
	state, err := client.DesiredState(context.Background(), 0)
	if err != nil {
		t.Fatal(err)
	}
	if len(state.Users) != 1 || len(state.Users[0].PublicVolumeClaims) != 2 {
		t.Fatalf("desired public claims = %+v", state.Users)
	}
	user := desiredUser(state.Users[0])
	for _, object := range project.UserObjects(&desired.State{}, user) {
		if object.Resource.Plural != "resourcequotas" {
			continue
		}
		hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
		if hard["persistentvolumeclaims"] != "3" || hard["requests.storage"] != "3221225472" {
			t.Fatalf("quota from HTTP desired = %+v, want Home+2 public = 3 / 3Gi", hard)
		}
		return
	}
	t.Fatal("no quota rendered")
}
