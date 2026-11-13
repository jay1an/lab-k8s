package controller

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
)

type fakeAPI struct {
	mu         sync.Mutex
	requests   []string
	patches    []string
	namespaces []map[string]any
}

func (f *fakeAPI) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		f.requests = append(f.requests, r.Method+" "+r.URL.Path)
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/api/v1/namespaces":
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{"items": f.namespaces})
		case r.Method == http.MethodPatch && strings.Contains(r.URL.Path, "/serviceaccounts/default"):
			f.patches = append(f.patches, r.URL.Path)
			_, _ = w.Write([]byte(`{}`))
		case r.Method == http.MethodPatch:
			_, _ = w.Write([]byte(`{}`))
		default:
			http.NotFound(w, r)
		}
	}))
}

func TestReconcileAppliesEveryObjectAndDisablesTokens(t *testing.T) {
	api := &fakeAPI{}
	server := api.server(t)
	defer server.Close()
	client, _ := kube.New(server.URL, "", nil)
	state := &desired.State{
		Version:     1,
		Provisioner: desired.Provisioner{Namespace: "lab-coder-pilot", ServiceAccount: "coder"},
		Coder:       desired.Coder{Namespace: "lab-coder-pilot", ServicePort: 18443},
		Users: []desired.User{{
			UserID:   "585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
			Username: "alice",
			Status:   desired.StatusActive,
			Tier:     desired.TierBasic,
			Quota:    desired.Quota{CPUMillicores: 8000, MemoryBytes: 34359738368, Pods: 2},
			Home:     desired.Home{Claim: "home-alice"},
		}},
	}
	ctrl := &Controller{Client: client, Source: staticSource{state: state}}
	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	if len(statuses) != 1 || !statuses[0].Ready {
		t.Fatalf("statuses = %+v", statuses)
	}
	if statuses[0].Applied != 6 {
		t.Fatalf("applied %d objects, want 6", statuses[0].Applied)
	}
	if len(api.patches) != 1 {
		t.Fatalf("default service account patches = %d, want 1", len(api.patches))
	}
	seenNamespaceFirst := false
	for _, request := range api.requests {
		if strings.HasPrefix(request, "PATCH /api/v1/namespaces/coder-u-") && !strings.Contains(request, "/serviceaccounts/") {
			seenNamespaceFirst = true
			break
		}
	}
	if !seenNamespaceFirst {
		t.Fatalf("the namespace was not applied: %v", api.requests)
	}
}

func TestReconcileRetiresUnknownNamespacesWithoutDeleting(t *testing.T) {
	api := &fakeAPI{namespaces: []map[string]any{
		{"metadata": map[string]any{"name": "coder-u-00000000-0000-0000-0000-000000000001", "labels": map[string]any{
			"lab.example.org/managed-by": "lab-runtime",
		}}},
		{"metadata": map[string]any{"name": "lab-coder-pilot-ws", "labels": map[string]any{}}},
	}}
	server := api.server(t)
	defer server.Close()
	client, _ := kube.New(server.URL, "", nil)
	ctrl := &Controller{Client: client, Source: staticSource{state: &desired.State{
		Version:     1,
		Provisioner: desired.Provisioner{Namespace: "lab-coder-pilot", ServiceAccount: "coder"},
		Coder:       desired.Coder{Namespace: "lab-coder-pilot", ServicePort: 18443},
	}}}
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	retired := false
	for _, request := range api.requests {
		if strings.Contains(request, "coder-u-00000000-0000-0000-0000-000000000001") {
			retired = true
		}
		if strings.Contains(request, "DELETE") {
			t.Fatal("reconcile must never delete a namespace or a claim")
		}
	}
	if !retired {
		t.Fatalf("expected the orphaned namespace to be labelled: %v", api.requests)
	}
}

func TestReconcileDoesNotWriteWhenStateIsUnavailable(t *testing.T) {
	api := &fakeAPI{}
	server := api.server(t)
	defer server.Close()
	client, _ := kube.New(server.URL, "", nil)
	ctrl := &Controller{Client: client, Source: staticSource{err: errors.New("backend down")}}
	if _, err := ctrl.Reconcile(context.Background()); err == nil {
		t.Fatal("expected an error when the trusted state cannot be loaded")
	}
	if len(api.requests) != 0 {
		t.Fatalf("no API call is allowed without trusted state, got %v", api.requests)
	}
}

type staticSource struct {
	state *desired.State
	err   error
}

func (s staticSource) Name() string { return "test" }

func (s staticSource) Load(context.Context) (*desired.State, error) {
	if s.err != nil {
		return nil, s.err
	}
	return s.state, nil
}

func TestReadyRequiresBothStateAndAPI(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(`{"gitVersion":"v1.36.6"}`))
	}))
	defer server.Close()
	client, _ := kube.New(server.URL, "", nil)
	ctrl := &Controller{Client: client, Source: staticSource{state: &desired.State{Version: 1}}}
	if err := ctrl.Ready(context.Background()); err != nil {
		t.Fatalf("ready: %v", err)
	}
	ctrl.Source = staticSource{err: errors.New("down")}
	if err := ctrl.Ready(context.Background()); err == nil {
		t.Fatal("expected readiness to fail without a snapshot")
	}
	_ = time.Second
}
