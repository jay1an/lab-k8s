package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestCoordinatorHomeStorageSurvivesPolicyWireAndController(t *testing.T) {
	// Serialize the producer's documented JSON field, not the consumer's typed
	// struct: otherwise an omitted consumer field is lost before the test starts.
	data, err := json.Marshal(state(false))
	if err != nil {
		t.Fatal(err)
	}
	var wire map[string]any
	if err := json.Unmarshal(data, &wire); err != nil {
		t.Fatal(err)
	}
	user := wire["users"].([]any)[0].(map[string]any)
	user["quota"].(map[string]any)["home_storage_bytes"] = int64(64 << 20)
	wire["users"] = []any{user}
	data, err = json.Marshal(wire)
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet && r.URL.Path == "/internal/v1/runtime/desired-state" {
			_, _ = w.Write(data)
			return
		}
		_, _ = w.Write([]byte(`{"accepted":1,"rejected":0}`))
	}))
	defer server.Close()
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	ctrl := newController(t, kubeAPI, &fakePolicy{state: state(false)})
	ctrl.Policy = policy.New(server.URL, "synthetic-runtime-token")
	ctrl.PilotOwners = []string{testUser}
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	quota := kubeAPI.applied("/api/v1/namespaces/" + testNS + "/resourcequotas/lab-runtime-budget")
	if quota == nil {
		t.Fatal("controller did not project quota")
	}
	hard := quota["spec"].(map[string]any)["hard"].(map[string]any)
	if hard["persistentvolumeclaims"] != "1" || hard["requests.storage"] != "67108864" {
		t.Fatalf("Home not ready yet must still permit the budgeted PVC; got hard=%v", hard)
	}
}
