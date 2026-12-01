package controller

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"strconv"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func TestCoordinatorR31NActualPolicyToQuota(t *testing.T) {
	raw, err := os.ReadFile(os.Getenv("R31N_DESIRED"))
	if err != nil {
		t.Fatal(err)
	}
	calls := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/internal/v1/runtime/desired-state" {
			http.NotFound(w, r)
			return
		}
		calls++
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(raw)
	}))
	defer server.Close()
	state, err := policy.New(server.URL, "synthetic-runtime").DesiredState(context.Background(), 0)
	if err != nil {
		t.Fatal(err)
	}
	if err := state.Validate(); err != nil {
		t.Fatalf("actual producer response fails real validation: %v", err)
	}
	if calls != 1 {
		t.Fatalf("real Client requests=%d", calls)
	}
	expected := map[string]struct {
		home   int64
		public int
	}{
		"11111111-1111-4111-8111-111111111111": {1 << 30, 2},
		"22222222-2222-4222-8222-222222222222": {100 << 30, 2},
		"33333333-3333-4333-8333-333333333333": {1 << 30, 0},
	}
	seen := 0
	for _, source := range state.Users {
		want, ok := expected[source.UserID]
		if !ok {
			continue
		}
		seen++
		t.Run(source.UserID[:8], func(t *testing.T) {
			user := desiredUser(source)
			if user.Quota.HomeStorageBytes != want.home {
				t.Fatalf("personal Home capacity changed: %d", user.Quota.HomeStorageBytes)
			}
			found := false
			for _, object := range project.UserObjects(&desired.State{}, user) {
				if object.Resource.Plural != "resourcequotas" {
					continue
				}
				found = true
				hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
				for field, value := range map[string]string{
					"persistentvolumeclaims": strconv.Itoa(1 + want.public),
					"requests.storage":       strconv.FormatInt(want.home+int64(want.public)*(1<<30), 10),
					"requests.cpu":           "4000m", "limits.cpu": "4000m",
					"requests.memory": "17179869184", "limits.memory": "17179869184",
					"pods": "2", "requests.nvidia.com/gpu": "0",
				} {
					if hard[field] != value {
						t.Errorf("actual Policy→Client→desiredUser→quota %s=%v want %s", field, hard[field], value)
					}
				}
			}
			if !found {
				t.Fatal("no final ResourceQuota")
			}
		})
	}
	if seen != len(expected) {
		t.Fatalf("actual users verified=%d", seen)
	}
}
