package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const (
	testUser = "11111111-1111-4111-8111-111111111111"
	testWS   = "22222222-2222-4222-8222-222222222222"
	testNS   = "coder-u-11111111-1111-4111-8111-111111111111"
	testUID  = "abcdef01-2345-6789-abcd-ef0123456789"
)

// fakeKube records applies and serves pod listings.
type fakeKube struct {
	mu          sync.Mutex
	applies     map[string]map[string]any
	pods        []map[string]any
	objects     map[string][]map[string]any
	failList    bool
	listBody    map[string]string
	failListFor map[string]bool
	getCounts   map[string]int
	getObjects  map[string]map[string]any
	applyHook   func(path string, body map[string]any)
}

func (f *fakeKube) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		if f.getCounts != nil && r.Method == http.MethodGet {
			f.getCounts[r.URL.Path]++
		}
		w.Header().Set("Content-Type", "application/json")
		// An empty Kubernetes collection uses an explicit array.
		list := func(rows []map[string]any) {
			if rows == nil {
				rows = []map[string]any{}
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"items": rows})
		}
		switch {
		case r.Method == http.MethodGet && f.listBody[r.URL.Path] != "":
			_, _ = w.Write([]byte(f.listBody[r.URL.Path]))
		case r.Method == http.MethodGet && f.getObjects[r.URL.Path] != nil:
			_ = json.NewEncoder(w).Encode(f.getObjects[r.URL.Path])
		case r.Method == http.MethodGet && (strings.Contains(r.URL.Path, "/snapshots/") || strings.Contains(r.URL.Path, "/backups/")):
			http.NotFound(w, r)
		case r.Method == http.MethodPost && (strings.HasSuffix(r.URL.Path, "/snapshots") || strings.HasSuffix(r.URL.Path, "/backups")):
			body := map[string]any{}
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
				t.Error(err)
				w.WriteHeader(http.StatusBadRequest)
				return
			}
			path := r.URL.Path + "/" + stringValue(nestedMap(body, "metadata")["name"])
			if f.getObjects[path] != nil {
				w.WriteHeader(http.StatusConflict)
				return
			}
			f.applies[path] = body
			f.getObjects[path] = body
			if f.applyHook != nil {
				f.applyHook(path, body)
			}
			w.WriteHeader(http.StatusCreated)
			_ = json.NewEncoder(w).Encode(f.getObjects[path])
		case r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/recurringjobs/"):
			http.NotFound(w, r)
		case r.Method == http.MethodDelete && strings.Contains(r.URL.Path, "/recurringjobs/"):
			body := map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.applies["DELETE "+r.URL.Path] = body
			_, _ = w.Write([]byte(`{}`))
		case r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/apis/"):
			if f.failListFor[r.URL.Path] {
				w.WriteHeader(http.StatusInternalServerError)
				_, _ = w.Write([]byte(`{"message":"apiserver unavailable"}`))
				return
			}
			list(f.objects[r.URL.Path])
		case r.Method == http.MethodGet && r.URL.Path == "/api/v1/pods":
			if f.failList {
				w.WriteHeader(http.StatusInternalServerError)
				_, _ = w.Write([]byte(`{"message":"apiserver unavailable"}`))
				return
			}
			list(f.pods)
		case r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/persistentvolumeclaims/"):
			if obj, ok := f.getObjects[r.URL.Path]; ok {
				_ = json.NewEncoder(w).Encode(obj)
				return
			}
			http.NotFound(w, r)
		case r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/api/v1/namespaces/"):
			name := strings.TrimPrefix(r.URL.Path, "/api/v1/namespaces/")
			obj, ok := f.applies["namespace/"+name]
			if !ok {
				http.NotFound(w, r)
				return
			}
			_ = json.NewEncoder(w).Encode(obj)
		case r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/api/v1/persistentvolumes/"):
			name := strings.TrimPrefix(r.URL.Path, "/api/v1/persistentvolumes/")
			if obj, ok := f.getObjects["pv/"+name]; ok {
				_ = json.NewEncoder(w).Encode(obj)
				return
			}
			http.NotFound(w, r)
		case r.Method == http.MethodPatch:
			segments := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
			// /api/v1/namespaces/<name> is the cluster-scoped Namespace object.
			namespaceObject := len(segments) == 4 && segments[0] == "api" && segments[1] == "v1" && segments[2] == "namespaces"
			clusterObject := strings.HasPrefix(r.URL.Path, "/api/v1/persistentvolumes/")
			namespaced := strings.Contains(r.URL.Path, "/namespaces/")
			if !namespaceObject && !clusterObject && !namespaced {
				w.WriteHeader(http.StatusNotFound)
				_, _ = w.Write([]byte(`{"message":"the server could not find the requested resource"}`))
				return
			}
			body := map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.applies[r.URL.Path] = body
			if f.applyHook != nil {
				f.applyHook(r.URL.Path, body)
			}
			_, _ = w.Write([]byte(`{}`))
		case r.Method == http.MethodGet && r.URL.Path == "/version":
			_, _ = w.Write([]byte(`{"gitVersion":"v1.36.6"}`))
		default:
			_, _ = w.Write([]byte(`{}`))
		}
	}))
}

func (f *fakeKube) applied(path string) map[string]any {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.applies[path]
}

// fakePolicy implements the frozen v1.1 runtime surface.
type fakePolicy struct {
	mu                  sync.Mutex
	state               policy.DesiredState
	statusReports       []policy.NamespaceStatus
	statusAck           *policy.ReportAck
	observations        []policy.Observation
	observationReject   []map[string]string
	observationAccepted *int
	releases            []string
	releaseBodies       []policy.ReleasedRequest
	releaseFails        bool
	neverCreatedCalls   []policy.NeverCreatedReleaseRequest
	neverCreatedRelease bool
	neverCreatedStatus  int
	bindingCalls        []policySSDBinding
	homeTask            *policy.HomeTask
	homeTaskNext        *policy.HomeTask
	homeTaskClaims      int
	homeReports         []policy.HomeTaskReport
	homeBackupTask      *policy.HomeBackupTask
	homeBackupReports   []map[string]any
	homeBackupStatus    int
	homeBackupAttempts  []int
	homeInitBodies      []map[string]any
	activePods          []policy.ActivePod
	succeededPods       []policy.ActivePod
	activeErr           bool
	activeMismatch      bool
	activeQuery         string
}

func (f *fakePolicy) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		switch {
		case r.URL.Path == "/internal/v1/runtime/desired-state":
			_ = json.NewEncoder(w).Encode(f.state)
		case r.URL.Path == "/internal/v1/runtime/namespaces":
			var body struct {
				Statuses []policy.NamespaceStatus `json:"statuses"`
			}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.statusReports = append(f.statusReports, body.Statuses...)
			w.WriteHeader(http.StatusAccepted)
			ack := policy.ReportAck{Accepted: len(body.Statuses)}
			if f.statusAck != nil {
				ack = *f.statusAck
			}
			_ = json.NewEncoder(w).Encode(ack)
		case strings.HasSuffix(r.URL.Path, "/active-pods"):
			f.activeQuery = r.URL.RawQuery
			if f.activeErr {
				w.WriteHeader(http.StatusInternalServerError)
				_, _ = w.Write([]byte(`{"message":"synthetic"}`))
				return
			}
			parts := strings.Split(strings.Trim(r.URL.Path, "/"), "/")
			workspace := parts[3]
			q := r.URL.Query()
			revision, _ := strconv.ParseInt(q.Get("spec_revision"), 10, 64)
			build := q.Get("build_id")
			if f.activeMismatch {
				build = "99999999-9999-4999-8999-999999999999"
			}
			reservation := q.Get("reservation_id")
			_ = json.NewEncoder(w).Encode(policy.ActivePods{WorkspaceID: workspace, BuildID: build,
				ReservationID: reservation, SpecRevision: revision, Namespace: q.Get("namespace"),
				ReservationState: "COMMITTED", Pods: f.activePods, SucceededPods: f.succeededPods})
		case r.URL.Path == "/internal/v1/runtime/observations":
			var body struct {
				Observations []policy.Observation `json:"observations"`
			}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.observations = append(f.observations, body.Observations...)
			w.WriteHeader(http.StatusAccepted)
			if f.observationReject != nil {
				_ = json.NewEncoder(w).Encode(map[string]any{"accepted": 0,
					"rejected": f.observationReject, "drifts": []any{}})
				return
			}
			accepted := len(body.Observations)
			if f.observationAccepted != nil {
				accepted = *f.observationAccepted
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"accepted": accepted, "rejected": []any{}, "drifts": []any{}})
		case strings.Contains(r.URL.Path, "/ssd/spaces/") && strings.HasSuffix(r.URL.Path, "/binding-status"):
			body := struct {
				OwnerID  string                    `json:"owner_id"`
				Revision int64                     `json:"revision"`
				Ready    bool                      `json:"ready"`
				Evidence policy.SSDBindingEvidence `json:"evidence"`
			}{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.bindingCalls = append(f.bindingCalls, policySSDBinding{OwnerID: body.OwnerID, Revision: body.Revision, Ready: body.Ready, Evidence: body.Evidence})
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ok"})
		case strings.HasSuffix(r.URL.Path, "/released-never-created"):
			body := policy.NeverCreatedReleaseRequest{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.neverCreatedCalls = append(f.neverCreatedCalls, body)
			if f.neverCreatedStatus != 0 && f.neverCreatedStatus != http.StatusOK {
				w.WriteHeader(f.neverCreatedStatus)
				_, _ = w.Write([]byte(`{"code":"unavailable","message":"synthetic"}`))
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"released": f.neverCreatedRelease})
		case strings.HasSuffix(r.URL.Path, "/storage/tasks/claim"):
			f.homeTaskClaims++
			task := f.homeTask
			if f.homeTaskClaims > 1 && f.homeTaskNext != nil {
				task = f.homeTaskNext
			}
			if task == nil {
				_ = json.NewEncoder(w).Encode(map[string]any{"task": nil})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"task": task})
		case strings.Contains(r.URL.Path, "/storage/tasks/") && strings.HasSuffix(r.URL.Path, "/init"):
			body := map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.homeInitBodies = append(f.homeInitBodies, body)
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ok"})
		case strings.HasSuffix(r.URL.Path, "/storage/home/backups/claim"):
			if f.homeBackupTask == nil {
				_ = json.NewEncoder(w).Encode(map[string]any{"task": nil})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"task": f.homeBackupTask})
		case strings.Contains(r.URL.Path, "/storage/home/backups/") && strings.HasSuffix(r.URL.Path, "/report"):
			body := map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			if attempt, ok := body["attempt"].(float64); ok {
				f.homeBackupAttempts = append(f.homeBackupAttempts, int(attempt))
			}
			if f.homeBackupStatus != 0 && f.homeBackupStatus != http.StatusOK {
				w.WriteHeader(f.homeBackupStatus)
				_, _ = w.Write([]byte(`{"code":"conflict","message":"stale lease"}`))
				return
			}
			f.homeBackupReports = append(f.homeBackupReports, body)
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ok"})
		case strings.Contains(r.URL.Path, "/storage/tasks/") && strings.HasSuffix(r.URL.Path, "/report"):
			body := policy.HomeTaskReport{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.homeReports = append(f.homeReports, body)
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "ok"})
		case strings.HasSuffix(r.URL.Path, "/released"):
			body := policy.ReleasedRequest{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			f.releaseBodies = append(f.releaseBodies, body)
			f.releases = append(f.releases, body.WorkspaceID)
			if f.releaseFails {
				_, _ = w.Write([]byte(`{"released":false}`))
				return
			}
			_, _ = w.Write([]byte(`{"released":true}`))
		default:
			http.NotFound(w, r)
		}
	}))
}

func state(homeReady bool) policy.DesiredState {
	s := policy.DesiredState{
		APIVersion: "lab.internal/v1", Kind: "DesiredState", Version: 1,
		GeneratedAt: time.Date(2026, 11, 14, 0, 0, 0, 0, time.UTC), Revision: 7,
		Users: []policy.User{{
			UserID: testUser, Username: "alice", Status: "active", Tier: "basic",
			Namespace: testNS, OwnerLabel: testUser,
			Quota:   policy.QuotaProjection{CPUMillicores: 0, MemoryBytes: 0, Pods: 0},
			Home:    policy.HomeProjection{Ready: homeReady, Claim: policy.HomeClaimFor(testUser)},
			Scratch: policy.ScratchProjection{Enabled: false},
			Workspaces: []policy.WorkspaceProjection{
				{ID: testWS, State: "running", SpecRevision: 1,
					BuildID:       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"},
			},
			Revision: 3,
		}},
	}
	s.Provisioner.Namespace = "lab-coder-official"
	s.Provisioner.ServiceAccount = "coder"
	s.Coder.Namespace = "lab-coder-official"
	s.Coder.ServicePort = 18443
	return s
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
	return &Controller{
		Client: client, Policy: policy.New(policyServer.URL, "runtime-test-token"),
		Store: &MemoryStore{}, Now: func() time.Time { return time.Date(2026, 11, 14, 0, 30, 0, 0, time.UTC) },
	}
}

func TestProjectsNamespaceBeforeHomeWithExplicitZeros(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false)}
	ctrl := newController(t, kubeAPI, policyAPI)

	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	if len(statuses) != 1 || !statuses[0].Ready || statuses[0].Applied == 0 {
		t.Fatalf("statuses = %+v", statuses)
	}

	ns := kubeAPI.applied("/api/v1/namespaces/" + testNS)
	if ns == nil {
		t.Fatal("the namespace must be projected before any home exists")
	}
	annotations := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	if annotations[project.HomeReadyAnno] != "false" {
		t.Fatalf("home-ready annotation = %v", annotations[project.HomeReadyAnno])
	}

	quota := kubeAPI.applied("/api/v1/namespaces/" + testNS + "/resourcequotas/lab-runtime-budget")
	hard := quota["spec"].(map[string]any)["hard"].(map[string]any)
	for _, key := range []string{"pods", "requests.cpu", "limits.cpu", "requests.memory", "limits.memory", "requests.nvidia.com/gpu", "limits.nvidia.com/gpu"} {
		if hard[key] != "0" {
			t.Fatalf("%s = %v, want an explicit zero", key, hard[key])
		}
	}

	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.statusReports) != 1 || !policyAPI.statusReports[0].Ready {
		t.Fatalf("namespace status report = %+v", policyAPI.statusReports)
	}
	if policyAPI.statusReports[0].Namespace != testNS {
		t.Fatalf("reported namespace = %s", policyAPI.statusReports[0].Namespace)
	}
}

func TestOlderSnapshotIsNotApplied(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(true)}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("first reconcile: %v", err)
	}

	// A stale snapshot revision must be refused outright.
	stale := state(true)
	stale.Revision = 6
	policyAPI.mu.Lock()
	policyAPI.state = stale
	policyAPI.mu.Unlock()
	kubeAPI.mu.Lock()
	kubeAPI.applies = map[string]map[string]any{}
	kubeAPI.mu.Unlock()

	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("second reconcile: %v", err)
	}
	if kubeAPI.applied("/api/v1/namespaces/"+testNS) != nil {
		t.Fatal("an older snapshot must not be applied")
	}
	if ctrl.Stats().StaleSkipped == 0 {
		t.Fatal("the stale skip must be counted")
	}
}

func TestObservationCarriesUIDAndMissingState(t *testing.T) {
	withPod := state(true)
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNS, "uid": testUID,
				"labels": map[string]any{project.WorkspaceIDLabel: testWS,
					"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
					"lab.example/spec-revision":  "1"},
			},
			"spec": map[string]any{"containers": []any{map[string]any{
				"name":      "dev",
				"resources": map[string]any{"requests": map[string]any{"cpu": "2", "memory": "4Gi"}},
			}}},
			"status": map[string]any{"phase": "Pending"},
		}},
	}
	policyAPI := &fakePolicy{state: withPod}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("reconcile: %v", err)
	}

	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.observations) != 1 {
		t.Fatalf("observations = %+v", policyAPI.observations)
	}
	obs := policyAPI.observations[0]
	if obs.State != "pending" || obs.UID != testUID || obs.CPU != 2000 || obs.WorkspaceID != testWS {
		t.Fatalf("observation = %+v", obs)
	}
}

func TestListFailureIsNotDisappearance(t *testing.T) {
	policyAPI := &fakePolicy{state: state(true)}
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNS, "uid": testUID,
				"labels": map[string]any{project.WorkspaceIDLabel: testWS,
					"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
					"lab.example/spec-revision":  "1"},
			},
			"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
			"status": map[string]any{"phase": "Running"},
		}},
	}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("first reconcile: %v", err)
	}

	kubeAPI.mu.Lock()
	kubeAPI.failList = true
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err == nil {
		t.Fatal("a LIST failure must surface as an error")
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releases) != 0 {
		t.Fatalf("a LIST failure released capacity: %v", policyAPI.releases)
	}
}

func TestUnconfirmedReleaseKeepsEvidenceAndRetries(t *testing.T) {
	policyAPI := &fakePolicy{state: state(true), releaseFails: true}
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNS, "uid": testUID,
				"labels": map[string]any{
					project.WorkspaceIDLabel:     testWS,
					"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
					"lab.example/spec-revision":  "1",
				},
			},
			"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
			"status": map[string]any{"phase": "Running"},
		}},
	}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("first reconcile: %v", err)
	}
	kubeAPI.mu.Lock()
	kubeAPI.pods = nil
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("second reconcile: %v", err)
	}
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("third reconcile: %v", err)
	}

	policyAPI.mu.Lock()
	calls := len(policyAPI.releaseBodies)
	policyAPI.mu.Unlock()
	if calls == 0 {
		t.Fatal("an unconfirmed release must be retried")
	}
	if ctrl.Stats().UnconfirmedReleases == 0 {
		t.Fatal("the unconfirmed release must be counted")
	}

	// The evidence was kept: a later confirmation releases the same instance.
	policyAPI.mu.Lock()
	policyAPI.releaseFails = false
	policyAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("fourth reconcile: %v", err)
	}
	if ctrl.Stats().Releases != 1 {
		t.Fatalf("releases = %d, want 1", ctrl.Stats().Releases)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	last := policyAPI.releaseBodies[len(policyAPI.releaseBodies)-1]
	if last.ObjectUID != testUID || last.BuildID == "" || last.ReservationID == "" || last.SpecRevision != 1 || last.ScanID == "" {
		t.Fatalf("release body lost the instance identity: %+v", last)
	}
}

func TestObservationCarriesScanAndInstanceIdentity(t *testing.T) {
	policyAPI := &fakePolicy{state: state(true)}
	policyAPI.state.Users[0].Workspaces[0].SpecRevision = 4
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNS, "uid": testUID,
				"labels": map[string]any{
					project.WorkspaceIDLabel:     testWS,
					"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
					"lab.example/spec-revision":  "4",
				},
			},
			"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
			"status": map[string]any{"phase": "Running"},
		}},
	}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	policyAPI.mu.Lock()
	if len(policyAPI.observations) != 1 {
		policyAPI.mu.Unlock()
		t.Fatalf("expected a current observation")
	}
	obs := policyAPI.observations[0]
	policyAPI.mu.Unlock()
	if obs.ScanID == "" || !obs.ListComplete {
		t.Fatalf("observation lacks scan evidence: %+v", obs)
	}
	if obs.BuildID == "" || obs.ReservationID == "" || obs.SpecRevision != 4 {
		t.Fatalf("observation lacks instance identity: %+v", obs)
	}

	// A pod without the protected labels is not evidence for any reservation.
	kubeAPI.mu.Lock()
	kubeAPI.pods[0]["metadata"].(map[string]any)["labels"] = map[string]any{project.WorkspaceIDLabel: testWS}
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("reconcile without labels: %v", err)
	}
	if ctrl.Stats().SkippedPods == 0 {
		t.Fatal("a pod without instance labels must be skipped, not reported")
	}
}

func TestMissingObservationKeepsNameAndUID(t *testing.T) {
	policyAPI := &fakePolicy{state: state(true)}
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNS, "uid": testUID,
				"labels": map[string]any{
					project.WorkspaceIDLabel:     testWS,
					"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
					"lab.example/spec-revision":  "1",
				},
			},
			"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
			"status": map[string]any{"phase": "Running"},
		}},
	}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("first reconcile: %v", err)
	}
	kubeAPI.mu.Lock()
	kubeAPI.pods = nil
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("second reconcile: %v", err)
	}
	policyAPI.mu.Lock()
	for _, obs := range policyAPI.observations {
		if obs.State == "missing" {
			policyAPI.mu.Unlock()
			t.Fatalf("first absent scan published a terminal observation: %+v", obs)
		}
	}
	policyAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("confirm absence: %v", err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	var missing *policy.Observation
	for i := range policyAPI.observations {
		if policyAPI.observations[i].State == "missing" {
			missing = &policyAPI.observations[i]
		}
	}
	if missing == nil {
		t.Fatal("no missing observation was reported")
	}
	if missing.Name != "ws-a" || missing.UID != testUID || !missing.ListComplete || missing.ScanID == "" {
		t.Fatalf("missing observation dropped the object identity: %+v", missing)
	}
}

func TestReleaseNeedsRepeatedMissesAfterARealObservation(t *testing.T) {
	policyAPI := &fakePolicy{state: state(true)}
	kubeAPI := &fakeKube{
		applies: map[string]map[string]any{},
		pods: []map[string]any{{
			"metadata": map[string]any{
				"name": "ws-a", "namespace": testNS, "uid": testUID,
				"labels": map[string]any{project.WorkspaceIDLabel: testWS,
					"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
					"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
					"lab.example/spec-revision":  "1"},
			},
			"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
			"status": map[string]any{"phase": "Running"},
		}},
	}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("first reconcile: %v", err)
	}

	// Pod disappears. One miss is not enough for a previously running object.
	kubeAPI.mu.Lock()
	kubeAPI.pods = nil
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("second reconcile: %v", err)
	}
	policyAPI.mu.Lock()
	if len(policyAPI.releases) != 0 {
		t.Fatalf("released after a single miss: %v", policyAPI.releases)
	}
	policyAPI.mu.Unlock()

	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("third reconcile: %v", err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releases) != 1 || policyAPI.releases[0] != testWS {
		t.Fatalf("releases = %v", policyAPI.releases)
	}
}

func TestControllerOnlyManagesPilotOwners(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	two := state(false)
	other := two.Users[0]
	other.UserID = "22222222-2222-4222-8222-222222222222"
	other.Namespace = "coder-u-" + other.UserID
	other.OwnerLabel = other.UserID
	other.Home.Claim = "home-" + strings.ReplaceAll(other.UserID, "-", "")
	other.Workspaces = nil
	two.Users = append(two.Users, other)
	policyAPI := &fakePolicy{state: two}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.PilotOwners = []string{testUser}

	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil {
		t.Fatalf("reconcile: %v", err)
	}
	if len(statuses) != 1 || statuses[0].UserID != testUser {
		t.Fatalf("statuses = %+v, want only the pilot owner", statuses)
	}
	if got := ctrl.Stats().Users; got != 1 {
		t.Fatalf("stats.Users = %d, want 1", got)
	}
	if kubeAPI.applied("/api/v1/namespaces/"+other.Namespace) != nil {
		t.Fatal("the controller must not project a non-pilot owner")
	}
}

func TestFakeKubeRejectsNamespacedWriteWithoutNamespace(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	server := kubeAPI.server(t)
	defer server.Close()
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	resource := kube.GroupVersion("", "v1", "limitranges")
	_, err = client.ApplyObject(context.Background(), "lab-runtime", resource, "", "lab-runtime-limits",
		map[string]any{"apiVersion": "v1", "kind": "LimitRange", "metadata": map[string]any{"name": "lab-runtime-limits"}})
	if err == nil {
		t.Fatal("a namespaced write without a namespace must fail like the real API server")
	}
	if !strings.Contains(err.Error(), "404") {
		t.Fatalf("expected a 404, got %v", err)
	}
}

func TestNeverCreatedWorkspaceNeedsCompleteWorkloadEvidence(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false)}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatalf("reconcile %d: %v", i, err)
		}
	}
	stateNow, _ := ctrl.Store.Load(ctx)
	if got := stateNow.Observed[testWS].NeverCreated; got != 2 {
		t.Fatalf("never-created evidence = %d, want 2 complete scans", got)
	}
	if len(policyAPI.releases) != 0 {
		t.Fatalf("no release may be attempted before the no-object contract: %v", policyAPI.releases)
	}

	kubeAPI.failListFor = map[string]bool{"/apis/apps/v1/deployments": true}
	if _, err := ctrl.Reconcile(ctx); err == nil {
		t.Fatal("a failed workload list must abort the scan")
	}
	stateNow, _ = ctrl.Store.Load(ctx)
	if got := stateNow.Observed[testWS].NeverCreated; got != 2 {
		t.Fatalf("a failed list must not add evidence, got %d", got)
	}
}

func TestNeverCreatedResetsWhenAWorkloadObjectExists(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {{"metadata": map[string]any{
			"name": "ws-a", "namespace": testNS, "uid": testUID,
			"labels": map[string]any{project.WorkspaceIDLabel: testWS},
		}}},
	}}
	policyAPI := &fakePolicy{state: state(false)}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	stateNow, _ := ctrl.Store.Load(context.Background())
	if got := stateNow.Observed[testWS].NeverCreated; got != 0 {
		t.Fatalf("an existing workload must not count as never-created evidence: %d", got)
	}
}

func emptyLists(kinds ...string) map[string][]map[string]any {
	out := map[string][]map[string]any{}
	for _, kind := range kinds {
		out[kind] = nil
	}
	return out
}

func TestNeverCreatedReleasesExactlyOnceAfterCompleteScans(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatalf("reconcile %d: %v", i, err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("never-created calls = %d, want exactly one after two complete scans", len(policyAPI.neverCreatedCalls))
	}
	body := policyAPI.neverCreatedCalls[0]
	if body.WorkspaceID != testWS || !body.ListComplete || len(body.Pods) != 0 ||
		len(body.Controllers) != 0 || len(body.Jobs) != 0 || body.ScanID == "" {
		t.Fatalf("unexpected evidence body: %+v", body)
	}
	if body.ReservationID == "" || body.BuildID == "" || body.SpecRevision != 1 {
		t.Fatalf("evidence must carry the instance identity: %+v", body)
	}
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("a released instance must not be released again, calls = %d", len(policyAPI.neverCreatedCalls))
	}
}

func TestNeverCreatedRetainsWhenAControllerExists(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {{"metadata": map[string]any{
			"name": "ws-a", "namespace": testNS, "uid": testUID,
			"labels": map[string]any{project.WorkspaceIDLabel: testWS},
		}}},
	}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("an existing controller must block the release: %v", policyAPI.neverCreatedCalls)
	}
}

func TestNeverCreatedRetainsOnListFailure(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, failListFor: map[string]bool{"/apis/batch/v1/jobs": true}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err == nil {
		t.Fatal("a failed job list must abort the scan")
	}
	stateNow, _ := ctrl.Store.Load(context.Background())
	if stateNow.Observed[testWS].NeverCreated != 0 {
		t.Fatal("a failed list must not add evidence")
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatal("no release on an incomplete scan")
	}
}

func TestNeverCreatedKeepsEvidenceOnBackendUnavailable(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true,
		neverCreatedStatus: http.StatusServiceUnavailable}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("calls = %d, want one attempt", len(policyAPI.neverCreatedCalls))
	}
	policyAPI.neverCreatedStatus = http.StatusOK
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if len(policyAPI.neverCreatedCalls) != 2 {
		t.Fatalf("a retry after 503 must call again, got %d", len(policyAPI.neverCreatedCalls))
	}
}

func TestNeverCreatedResetsOnNewInstanceGeneration(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctx := context.Background()
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	next := state(false)
	next.Users[0].Workspaces[0].BuildID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
	next.Users[0].Workspaces[0].ReservationID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
	policyAPI.mu.Lock()
	policyAPI.state = next
	policyAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("a new build/reservation must restart the evidence: %v", policyAPI.neverCreatedCalls)
	}
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("two complete scans of the new instance should release once, got %d", len(policyAPI.neverCreatedCalls))
	}
}

func TestNeverCreatedSeesTrustedTemplateLabels(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/apps/v1/deployments": {{"metadata": map[string]any{
			"name": "ws-a", "namespace": testNS, "uid": testUID,
			"labels": map[string]any{"app": "coder-workspace", "workspace": testWS},
		}, "spec": map[string]any{"template": map[string]any{"metadata": map[string]any{
			"labels": map[string]any{project.WorkspaceIDLabel: testWS},
		}}}}},
	}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("the real template's deployment shape must block release: %v", policyAPI.neverCreatedCalls)
	}
}

func TestNeverCreatedBlocksOnUnattributedObject(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/batch/v1/jobs": {{"metadata": map[string]any{
			"name": "unlabelled", "namespace": testNS, "uid": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
			"labels": map[string]any{"app": "something"},
		}}},
	}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatal("an object that cannot be attributed makes the namespace not empty")
	}
}

func TestNeverCreatedReleasesANewInstanceAfterTheOldWasReleased(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("first instance release calls = %d", len(policyAPI.neverCreatedCalls))
	}
	next := state(false)
	next.Users[0].Workspaces[0].BuildID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
	next.Users[0].Workspaces[0].ReservationID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
	policyAPI.mu.Lock()
	policyAPI.state = next
	policyAPI.mu.Unlock()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 2 {
		t.Fatalf("a new instance must be released independently, calls = %d", len(policyAPI.neverCreatedCalls))
	}
	if body := policyAPI.neverCreatedCalls[1]; body.BuildID != "cccccccc-cccc-4ccc-8ccc-cccccccccccc" {
		t.Fatalf("second release must carry the new build, got %+v", body)
	}
}

func cronJobWithLabels(top, template map[string]any) map[string]any {
	metadata := map[string]any{"name": "cron-a", "namespace": testNS, "uid": "ffffffff-ffff-4fff-8fff-ffffffffffff"}
	if top != nil {
		metadata["labels"] = top
	}
	jobTemplate := map[string]any{"spec": map[string]any{"template": map[string]any{"metadata": map[string]any{}}}}
	if template != nil {
		jobTemplate["spec"].(map[string]any)["template"].(map[string]any)["metadata"].(map[string]any)["labels"] = template
	}
	return map[string]any{"metadata": metadata, "spec": map[string]any{"jobTemplate": jobTemplate}}
}

func TestNeverCreatedCronJobOwnership(t *testing.T) {
	otherWS := "12345678-1234-4234-8234-123456789012"
	for _, tc := range []struct {
		name        string
		top         map[string]any
		template    map[string]any
		wantRelease bool
	}{
		{"own", nil, map[string]any{project.WorkspaceIDLabel: testWS}, false},
		{"other", nil, map[string]any{project.WorkspaceIDLabel: otherWS}, true},
		{"unlabeled", nil, nil, false},
		{"conflict", map[string]any{project.WorkspaceIDLabel: testWS}, map[string]any{project.WorkspaceIDLabel: otherWS}, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
				"/apis/batch/v1/cronjobs": {cronJobWithLabels(tc.top, tc.template)},
			}}
			policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
			ctrl := newController(t, kubeAPI, policyAPI)
			for i := 0; i < 3; i++ {
				if _, err := ctrl.Reconcile(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
			if got := len(policyAPI.neverCreatedCalls) > 0; got != tc.wantRelease {
				t.Fatalf("release=%v, want %v (calls=%d)", got, tc.wantRelease, len(policyAPI.neverCreatedCalls))
			}
		})
	}
}

func TestNeverCreatedIgnoresObjectsOutsideManagedNamespaces(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{
		"/apis/batch/v1/jobs": {{"metadata": map[string]any{
			"name": "kube-system-job", "namespace": "kube-system", "uid": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
			"labels": map[string]any{"app": "system"},
		}}},
	}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("objects outside the two managed namespaces must not block: calls=%d", len(policyAPI.neverCreatedCalls))
	}
}

func TestSSDBindingReportedFromActualObjects(t *testing.T) {
	uid, gid := int64(10001), int64(10001)
	capacity := int64(10 << 30)
	user := state(false)
	user.Users[0].SSD = &policy.SSDProjection{SpaceID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
		OwnerID: testUser, Namespace: testNS, Status: "PROVISIONING", BackendReady: true,
		Claim: "ssd-claim", PV: "ssd-pv", NFSServer: "10.0.0.213", NFSPath: "/data/lab-ssd/users/x",
		UID: &uid, GID: &gid, Capacity: &capacity, Revision: 1}
	labels := map[string]any{"lab.example/owner-id": testUser, "lab.example/ssd-space-id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{
		"pv/ssd-pv": {"metadata": map[string]any{"uid": "pv-uid", "labels": labels},
			"spec": map[string]any{
				"capacity":    map[string]any{"storage": "10737418240"},
				"accessModes": []any{"ReadWriteMany"}, "persistentVolumeReclaimPolicy": "Retain",
				"claimRef": map[string]any{"name": "ssd-claim", "namespace": testNS, "uid": "pvc-uid"},
				"csi": map[string]any{"driver": "nfs.csi.k8s.io", "volumeAttributes": map[string]any{
					"server": "10.0.0.213", "share": "/data/lab-ssd/users/x"}},
			}},
		"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/ssd-claim": {
			"metadata": map[string]any{"uid": "pvc-uid", "labels": labels},
			"spec":     map[string]any{"volumeName": "ssd-pv"},
			"status":   map[string]any{"phase": "Bound", "capacity": map[string]any{"storage": "10737418240"}},
		},
	}}
	policyAPI := &fakePolicy{state: user}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(policyAPI.bindingCalls) != 1 || !policyAPI.bindingCalls[0].Ready {
		t.Fatalf("bound owner volumes must report ready: %+v", policyAPI.bindingCalls)
	}
	evidence := policyAPI.bindingCalls[0].Evidence
	if evidence.CapacityBytes != capacity || evidence.Server != "10.0.0.213" || evidence.Share != "/data/lab-ssd/users/x" || evidence.PVCUID == "" {
		t.Fatalf("binding evidence must carry the actual instance and source: %+v", evidence)
	}
}

func TestSSDBindingNotReadyWhenObjectsAreMissing(t *testing.T) {
	uid, gid := int64(10001), int64(10001)
	capacity := int64(10 << 30)
	user := state(false)
	user.Users[0].SSD = &policy.SSDProjection{SpaceID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
		OwnerID: testUser, Namespace: testNS, Status: "PROVISIONING", BackendReady: true,
		Claim: "ssd-claim", PV: "ssd-pv", NFSServer: "10.0.0.213", NFSPath: "/data/lab-ssd/users/x",
		UID: &uid, GID: &gid, Capacity: &capacity, Revision: 1}
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: user}
	ctrl := newController(t, kubeAPI, policyAPI)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(policyAPI.bindingCalls) != 1 || policyAPI.bindingCalls[0].Ready {
		t.Fatalf("missing objects must report not ready: %+v", policyAPI.bindingCalls)
	}
}

func TestSSDObjectsAreSinglePerOwner(t *testing.T) {
	uid, gid := int64(10001), int64(10001)
	capacity := int64(10 << 30)
	d := desired.State{}
	u := desired.User{UserID: testUser, Status: "active", Tier: "basic", Revision: 1,
		Quota: desired.Quota{CPUMillicores: 1000, MemoryBytes: 1 << 30, HomeStorageBytes: 100 << 30},
		Home:  desired.Home{Claim: "home-claim", Ready: true},
		SSD: &desired.SSD{BackendReady: true, Claim: "ssd-claim", PV: "ssd-pv",
			NFSServer: "10.0.0.213", NFSPath: "/data/lab-ssd/users/x", UID: uid, GID: gid, CapacityBytes: capacity}}
	objects := project.UserObjects(&d, u)
	pvs, pvcs := 0, 0
	for _, object := range objects {
		switch object.Resource.Plural {
		case "persistentvolumes":
			pvs++
		case "persistentvolumeclaims":
			pvcs++
		}
	}
	if pvs != 1 || pvcs != 1 {
		t.Fatalf("one owner must get exactly one SSD PV and PVC, got %d/%d", pvs, pvcs)
	}
}

type policySSDBinding struct {
	OwnerID  string
	Revision int64
	Ready    bool
	Evidence policy.SSDBindingEvidence
}
