package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const (
	testUser      = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
	testWorkspace = "06363c30-4869-437a-bc36-b40b36500fe7"
	testNamespace = "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
)

// fakeKube records applies and serves the handful of reads the controller does.
type fakeKube struct {
	mu       sync.Mutex
	applies  map[string]map[string]any
	names    []string
	pods     []map[string]any
	requires []string
}

func (f *fakeKube) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		f.requires = append(f.requires, r.Method+" "+r.URL.Path)
		w.Header().Set("Content-Type", "application/json")
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/api/v1/pods":
			_ = json.NewEncoder(w).Encode(map[string]any{"items": f.pods})
		case r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/api/v1/namespaces/"):
			name := strings.TrimPrefix(r.URL.Path, "/api/v1/namespaces/")
			obj, ok := f.applies["Namespace/"+name]
			if !ok {
				http.NotFound(w, r)
				return
			}
			_ = json.NewEncoder(w).Encode(obj)
		case r.Method == http.MethodPatch:
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			key := r.URL.Path
			f.applies[key] = body
			_, _ = w.Write([]byte(`{}`))
		case r.Method == http.MethodGet && r.URL.Path == "/version":
			_, _ = w.Write([]byte(`{"gitVersion":"v1.36.6"}`))
		default:
			_, _ = w.Write([]byte(`{}`))
		}
	}))
}

func (f *fakeKube) object(path string) map[string]any {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.applies[path]
}

// fakePolicy serves the v1.0 shapes the controller consumes.
type fakePolicy struct {
	mu           sync.Mutex
	budget       policy.Budget
	homeReady    bool
	revision     int64
	usage        []policy.UsageEntry
	released     []string
	reportCalled int
}

func (f *fakePolicy) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		switch {
		case strings.HasPrefix(r.URL.Path, "/api/v2/lab/platform/internal/v1/namespace-desired-state/"):
			_ = json.NewEncoder(w).Encode(policy.NamespaceDesired{
				CoderUserID: testUser,
				// W2 v1.0 still returns its own prefix; the controller must keep
				// the frozen name and report the drift.
				Namespace: "lab-ws-585608ca",
				Revision:  f.revision,
				Quota:     f.budget,
			})
		case strings.HasPrefix(r.URL.Path, "/api/v2/lab/platform/internal/v1/snapshot/"):
			_ = json.NewEncoder(w).Encode(map[string]any{
				"subject":       map[string]any{"coder_user_id": testUser, "username": "alice", "tier": "basic", "status": "active"},
				"limits":        f.budget,
				"home_ready":    f.homeReady,
				"revision":      f.revision,
				"pools_allowed": []string{"cpu"},
			})
		case strings.HasPrefix(r.URL.Path, "/api/v2/lab/platform/internal/v1/usage"):
			var body struct {
				Entries []policy.UsageEntry `json:"entries"`
			}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.usage = append(f.usage, body.Entries...)
			f.reportCalled++
			w.WriteHeader(http.StatusAccepted)
			_, _ = w.Write([]byte(`{"accepted":1,"rejected":0}`))
		case strings.Contains(r.URL.Path, "/released"):
			parts := strings.Split(strings.TrimSuffix(r.URL.Path, "/released"), "/")
			f.released = append(f.released, parts[len(parts)-1])
			_, _ = w.Write([]byte(`{"released":true}`))
		default:
			http.NotFound(w, r)
		}
	}))
}

func newController(t *testing.T, kubeAPI *fakeKube, policyAPI *fakePolicy) *Controller {
	t.Helper()
	kubeServer := kubeAPI.server(t)
	t.Cleanup(kubeServer.Close)
	policyServer := policyAPI.server(t)
	t.Cleanup(policyServer.Close)
	client, err := kube.New(kubeServer.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	policyClient := policy.New(policyServer.URL, []byte("0123456789012345678901234567890123456789"), "lab-runtime")
	return &Controller{
		Client:    client,
		Policy:    policyClient,
		Directory: staticDirectory{ids: []string{testUser}},
		Now:       func() time.Time { return time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC) },
	}
}

type staticDirectory struct{ ids []string }

func (s staticDirectory) Name() string { return "static" }
func (s staticDirectory) Users(context.Context) ([]string, error) {
	return s.ids, nil
}

func TestBootstrapNamespaceBeforeHome(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{homeReady: false, revision: 1} // no budget configured at all
	ctrl := newController(t, kubeAPI, policyAPI)

	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	if len(statuses) != 1 || !statuses[0].Ready {
		t.Fatalf("statuses = %+v", statuses)
	}
	if statuses[0].HomeReady {
		t.Fatal("home must not be reported ready")
	}
	if statuses[0].Namespace != testNamespace {
		t.Fatalf("namespace = %s", statuses[0].Namespace)
	}

	ns := kubeAPI.object("/api/v1/namespaces/" + testNamespace)
	if ns == nil {
		t.Fatal("the namespace was not applied before any home existed")
	}
	annotations := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	if annotations[project.HomeReadyAnno] != "false" {
		t.Fatalf("home-ready annotation = %v", annotations[project.HomeReadyAnno])
	}

	quota := kubeAPI.object("/api/v1/namespaces/" + testNamespace + "/resourcequotas/lab-runtime-budget")
	hard := quota["spec"].(map[string]any)["hard"].(map[string]any)
	// A brand new account has no budget: every dimension must be an explicit 0.
	for _, key := range []string{"pods", "requests.cpu", "limits.cpu", "requests.memory", "limits.memory", "requests.nvidia.com/gpu", "limits.nvidia.com/gpu"} {
		if hard[key] != "0" {
			t.Fatalf("%s = %v, want an explicit 0", key, hard[key])
		}
	}
}

func TestStaleSnapshotIsNotApplied(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{
		"Namespace/" + testNamespace: {
			"metadata": map[string]any{
				"name":        testNamespace,
				"annotations": map[string]any{project.RevisionAnno: "9"},
			},
		},
	}}
	policyAPI := &fakePolicy{revision: 4, homeReady: true}
	ctrl := newController(t, kubeAPI, policyAPI)

	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	if !strings.Contains(statuses[0].Message, "stale snapshot") {
		t.Fatalf("message = %q", statuses[0].Message)
	}
	if got := ctrl.Stats().StaleSkipped; got != 1 {
		t.Fatalf("stale skips = %d", got)
	}
	if _, ok := kubeAPI.applies["/api/v1/namespaces/"+testNamespace+"/resourcequotas/lab-runtime-budget"]; ok {
		t.Fatal("a stale snapshot must not overwrite the quota")
	}
}

func TestRunningAndPendingPodsAreReported(t *testing.T) {
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{
			{
				"metadata": map[string]any{
					"name": "ws-a", "namespace": testNamespace,
					"labels": map[string]any{
						project.WorkspaceIDLabel: testWorkspace,
						project.OwnerIDLabel:     testUser,
					},
				},
				"spec": map[string]any{"containers": []any{map[string]any{
					"name": "dev",
					"resources": map[string]any{
						"requests": map[string]any{"cpu": "2", "memory": "4Gi"},
						"limits":   map[string]any{"nvidia.com/gpu": "1"},
					},
				}}},
				"status": map[string]any{"phase": "Running"},
			},
			{
				"metadata": map[string]any{
					"name": "ws-a-pending", "namespace": testNamespace,
					"labels": map[string]any{
						project.WorkspaceIDLabel: testWorkspace,
						project.OwnerIDLabel:     testUser,
					},
				},
				"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
				"status": map[string]any{"phase": "Pending"},
			},
		},
	}
	policyAPI := &fakePolicy{revision: 2, homeReady: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if policyAPI.reportCalled == 0 {
		t.Fatal("usage was not reported")
	}
	found := false
	for _, entry := range policyAPI.usage {
		if entry.Spec.CPUMillicores == 2000 && entry.Spec.MemoryBytes == 4<<30 && entry.Spec.GPUStandard == 1 {
			found = true
		}
	}
	if !found {
		t.Fatalf("expected the running pod spec to be reported: %+v", policyAPI.usage)
	}
	if ctrl.Stats().Observed != 1 {
		t.Fatalf("observed workspaces = %d", ctrl.Stats().Observed)
	}
}

func TestDisappearedWorkspaceIsReleased(t *testing.T) {
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNamespace,
				"labels": map[string]any{project.WorkspaceIDLabel: testWorkspace, project.OwnerIDLabel: testUser},
			},
			"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
			"status": map[string]any{"phase": "Running"},
		}},
	}
	policyAPI := &fakePolicy{revision: 2, homeReady: true}
	ctrl := newController(t, kubeAPI, policyAPI)

	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("first reconcile: %v", err)
	}
	// The workspace stops: its pod disappears.
	kubeAPI.mu.Lock()
	kubeAPI.pods = nil
	kubeAPI.mu.Unlock()

	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("second reconcile: %v", err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.released) != 1 || policyAPI.released[0] != testWorkspace {
		t.Fatalf("released = %v", policyAPI.released)
	}
}

func TestNamespaceDriftIsReportedButFrozenNameKept(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{revision: 1, homeReady: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	if !strings.Contains(statuses[0].Message, "drift") {
		t.Fatalf("message = %q", statuses[0].Message)
	}
	if kubeAPI.object("/api/v1/namespaces/"+testNamespace) == nil {
		t.Fatal("the frozen coder-u-<uuid> namespace must still be created")
	}
	if kubeAPI.object("/api/v1/namespaces/lab-ws-585608ca") != nil {
		t.Fatal("the policy prefix must never be adopted")
	}
}
