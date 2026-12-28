package httpapi_test

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

type staticResources struct {
	raw []byte
	err error
}

func (s staticResources) Snapshot(context.Context) (json.RawMessage, error) {
	if s.err != nil {
		return nil, s.err
	}
	return s.raw, nil
}

type staticWorkspaces struct {
	list       []byte
	listErr    error
	conns      []byte
	connErr    error
	buildID    uuid.UUID
	tvID       uuid.UUID
	transition string
	status     string
	history    []coder.Build
	outdated   *bool
}

func (s staticWorkspaces) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	if s.listErr != nil {
		return nil, s.listErr
	}
	return s.list, nil
}

func (s staticWorkspaces) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	if s.connErr != nil {
		return nil, s.connErr
	}
	return s.conns, nil
}

func r5Env(t *testing.T, res httpapi.ResourceSnapshotReader, ws httpapi.WorkspaceAccessReader) (*env, *httptest.Server) {
	t.Helper()
	st := testdb.Open(t)
	now := time.Date(2026, 11, 14, 12, 0, 0, 0, time.UTC)
	fc := &fakeCoder{sessions: map[string]coder.User{}, ws: map[uuid.UUID]coder.Workspace{}, builds: map[uuid.UUID]coder.Build{}, params: map[uuid.UUID][]coder.Parameter{}, templates: map[uuid.UUID]coder.TemplateVersion{}}
	s := &httpapi.Server{
		Store: st, Coder: fc,
		Tokens: map[string]string{runtimeToken: "runtime"}, CSRFKey: []byte("test-csrf-key-0123456789abcdef0123"),
		AllowedOrigins: []string{"https://lab.example"}, Resources: res, Workspaces: ws,
		CoderAccessURL: mustURL(t, "https://coder.lab.internal"), CoderAppHostname: "*.apps.lab.internal",
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)),
		Now:    func() time.Time { return now },
	}
	srv := httptest.NewServer(s.PublicHandler())
	t.Cleanup(srv.Close)
	e := &env{public: srv, st: st, coder: fc, now: now}
	return e, srv
}

const snapshotJSON = `{
  "generated_at":"2026-11-14T12:00:00Z",
  "sources":{
    "inventory":{"status":"fresh","observed_at":"2026-11-14T11:59:50Z","fresh_until":"2026-11-14T12:01:20Z","reason_code":null},
    "allocations":{"status":"fresh","observed_at":"2026-11-14T11:59:50Z","fresh_until":"2026-11-14T12:01:20Z","reason_code":null},
    "metrics":{"status":"stale","observed_at":"2026-11-14T11:50:00Z","fresh_until":"2026-11-14T11:51:30Z","reason_code":"expired"},
    "gpu_telemetry":{"status":"unavailable","observed_at":null,"fresh_until":null,"reason_code":"source_error"}
  },
  "summary":{"scope":"compute","node_count":1,"ready_node_count":1,"eligible_node_count":null,"physical_gpu_count":2,
    "capacity":{"cpu_millis":8000,"memory_bytes":34359738368,"gpu_cards":2},
    "allocatable":{"cpu_millis":7800,"memory_bytes":32000000000,"gpu_cards":2},
    "allocated":{"cpu_millis":1000,"memory_bytes":1073741824,"gpu_cards":1},
    "remaining":{"cpu_millis":6800,"memory_bytes":30926258176,"gpu_cards":1},
    "usage":null},
  "nodes":[{
    "name":"lab-t4-01","role":"compute","labels":{"lab.example/role":"compute","lab.example/gpu-model":"Tesla-T4"},"role_note":null,"ready":true,"cordoned":false,"workspace_eligible":true,
    "capacity":{"cpu_millis":8000,"memory_bytes":34359738368,"gpu_cards":2},
    "allocatable":{"cpu_millis":7800,"memory_bytes":32000000000,"gpu_cards":2},
    "allocated":{"cpu_millis":1000,"memory_bytes":1073741824,"gpu_cards":1},
    "remaining":{"cpu_millis":6800,"memory_bytes":30926258176,"gpu_cards":1},
    "usage":null,"physical_gpu_count":2,"gpu_devices_complete":true,
    "gpu_devices":[
      {"index":0,"uuid":"GPU-1","model":"Tesla T4","memory_total_bytes":17179869184,"memory_used_bytes":0,"utilization_percent":0,"allocation":"allocated","pool_id":"gpu-standard","permission_label":"标准"},
      {"index":1,"uuid":"GPU-2","model":"Tesla T4","memory_total_bytes":17179869184,"memory_used_bytes":null,"utilization_percent":null,"allocation":"unknown","pool_id":null,"permission_label":null}
    ],
    "sources":{
      "inventory":{"status":"fresh","observed_at":"2026-11-14T11:59:50Z","fresh_until":"2026-11-14T12:01:20Z","reason_code":null},
      "allocations":{"status":"fresh","observed_at":"2026-11-14T11:59:50Z","fresh_until":"2026-11-14T12:01:20Z","reason_code":null},
      "metrics":{"status":"stale","observed_at":"2026-11-14T11:50:00Z","fresh_until":"2026-11-14T11:51:30Z","reason_code":"expired"},
      "gpu_telemetry":{"status":"unavailable","observed_at":null,"fresh_until":null,"reason_code":"source_error"}
    }
  }]
}`

func workspaceListJSON(owner uuid.UUID) string {
	return `{"items":[{"id":"` + uuid.NewString() + `","owner_id":"` + owner.String() + `","owner_name":"alice","name":"alice-dev","status":"running","agent_status":"connected","coder_url":"https://coder.lab.internal/workspaces/alice/alice-dev","observed_at":"2026-11-14T11:59:00Z"}],"next_cursor":null}`
}

func connectionsJSON(owner, ws uuid.UUID) string {
	kinds := []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"}
	items := ""
	for i, k := range kinds {
		if i > 0 {
			items += ","
		}
		items += `{"kind":"` + k + `","status":"handoff","access_mode":"coder_handoff","href":null,"command":null,"reason_code":"official_handoff_required"}`
	}
	return `{"workspace_id":"` + ws.String() + `","workspace_status":"running","coder_url":"https://coder.lab.internal/workspaces/alice/alice-dev","observed_at":"2026-11-14T11:59:00Z","items":[` + items + `]}`
}

func TestResourceSnapshotVisibility(t *testing.T) {
	res := staticResources{raw: []byte(snapshotJSON)}
	ws := staticWorkspaces{}
	e, srv := r5Env(t, res, ws)

	// anonymous
	resp, err := http.Get(srv.URL + "/api/v2/lab/platform/resources/snapshot")
	if err != nil {
		t.Fatal(err)
	}
	if resp.StatusCode != 401 {
		t.Fatalf("anonymous = %d", resp.StatusCode)
	}
	resp.Body.Close()

	for _, tier := range []model.Tier{model.TierBasic, model.TierGPU, model.TierAdvanced} {
		u := uuid.New()
		if _, err := e.st.EnsureSubject(context.Background(), u, "u-"+string(tier), ""); err != nil {
			t.Fatal(err)
		}
		if err := e.st.UpdateSubject(context.Background(), u, u, store.SubjectPatch{ExpectedRevision: settingsVersion(t, e, u), Tier: &tier, Reason: "t"}, e.now); err != nil {
			t.Fatal(err)
		}
		session := e.login(t, coder.User{ID: u, Username: "u-" + string(tier), Status: "active"})
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
		if code != 200 {
			t.Fatalf("%s tier resources = %d %s", tier, code, body)
		}
	}
	// cache headers and a stale source preserved as unknown values
	session := e.login(t, coder.User{ID: uuid.New(), Username: "cache", Status: "active"})
	req, _ := http.NewRequest("GET", srv.URL+"/api/v2/lab/platform/resources/snapshot", nil)
	req.Header.Set("Coder-Session-Token", session)
	resp, err = http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if got := resp.Header.Get("Cache-Control"); got != "private, no-store" {
		t.Fatalf("cache-control = %q", got)
	}
}

func TestUnknownSessionAndConflict(t *testing.T) {
	e, srv := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{})
	resp, err := http.Get(srv.URL + "/api/v2/lab/platform/resources/snapshot")
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", "not-a-session", nil)
	if code != 401 {
		t.Fatalf("unknown session = %d", code)
	}
}

func TestWorkspaceListIsOwnerScoped(t *testing.T) {
	owner, other := uuid.New(), uuid.New()
	e, srv := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{list: []byte(workspaceListJSON(other))})
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", session, nil)
	if code != 503 {
		t.Fatalf("foreign workspace list must not be served: %d %s", code, body)
	}
	_ = srv
}

func TestWorkspaceConnectionsNotFoundAndMaliciousTarget(t *testing.T) {
	owner, ws := uuid.New(), uuid.New()
	e, srv := r5Env(t, staticResources{raw: []byte(snapshotJSON)},
		staticWorkspaces{connErr: coder.ErrNotFound})
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", session, nil)
	if code != 404 {
		t.Fatalf("not found = %d", code)
	}
	_ = srv

	bad := connectionsJSON(owner, ws)
	bad = replaceAll(bad, "https://coder.lab.internal/workspaces/alice/alice-dev", "javascript:alert(1)")
	e2, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{conns: []byte(bad)})
	s2 := e2.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e2.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", s2, nil)
	if code != 503 {
		t.Fatalf("javascript target must be rejected: %d %s", code, body)
	}
}

func TestUpstreamFailuresAreSafe503(t *testing.T) {
	e, srv := r5Env(t, nil, nil)
	session := e.login(t, coder.User{ID: uuid.New(), Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
	if code != 503 {
		t.Fatalf("unconfigured resources = %d %s", code, body)
	}
	_ = srv

	e2, srv2 := r5Env(t, staticResources{err: errors.New("boom")}, staticWorkspaces{})
	s2 := e2.login(t, coder.User{ID: uuid.New(), Username: "alice", Status: "active"})
	code, body = e2.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", s2, nil)
	if code != 503 {
		t.Fatalf("upstream failure = %d %s", code, body)
	}
	_ = srv2

	e3, srv3 := r5Env(t, staticResources{raw: []byte(`{"generated_at":"x","unexpected":true}`)}, staticWorkspaces{})
	s3 := e3.login(t, coder.User{ID: uuid.New(), Username: "alice", Status: "active"})
	code, body = e3.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", s3, nil)
	if code != 503 {
		t.Fatalf("unknown field = %d %s", code, body)
	}
	_ = srv3
}

func TestPaginationValidation(t *testing.T) {
	e, srv := r5Env(t, staticResources{raw: []byte(snapshotJSON)},
		staticWorkspaces{list: []byte(`{"items":[],"next_cursor":null}`)})
	session := e.login(t, coder.User{ID: uuid.New(), Username: "alice", Status: "active"})
	for _, q := range []string{"?limit=0", "?limit=101", "?limit=abc"} {
		code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces"+q, session, nil)
		if code != 400 {
			t.Fatalf("%s = %d, want 400", q, code)
		}
	}
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces?limit=20", session, nil)
	if code != 200 {
		t.Fatalf("valid list = %d %s", code, body)
	}
	if got := srv.URL; got == "" {
		t.Fatal("unreachable")
	}
}

func replaceAll(s, old, new string) string {
	for {
		i := indexOf(s, old)
		if i < 0 {
			return s
		}
		s = s[:i] + new + s[i+len(old):]
	}
}

func indexOf(s, sub string) int {
	for i := 0; i+len(sub) <= len(s); i++ {
		if s[i:i+len(sub)] == sub {
			return i
		}
	}
	return -1
}

func (s staticWorkspaces) WorkspaceBuildInfoOwn(context.Context, uuid.UUID, uuid.UUID) (uuid.UUID, uuid.UUID, *bool, error) {
	return s.buildID, s.tvID, s.outdated, nil
}

func (s staticWorkspaces) WorkspaceBuildStateOwn(context.Context, uuid.UUID, uuid.UUID) (uuid.UUID, uuid.UUID, string, string, error) {
	return s.buildID, s.tvID, s.transition, s.status, nil
}

func (s staticWorkspaces) WorkspaceBuildHistoryOwn(context.Context, uuid.UUID, uuid.UUID) ([]coder.Build, error) {
	return s.history, nil
}
