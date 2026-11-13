package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strconv"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

const (
	runtimeToken     = "runtime-token-0000000000000001"
	storageToken     = "storage-token-0000000000000002"
	provisionerToken = "provisioner-token-000000000003"
)

// fakeCoder stands in for the official Coder API. It never talks to a real
// deployment; the point is that Lab API only trusts this verifier.
type fakeCoder struct {
	sessions map[string]coder.User
	ws       map[uuid.UUID]coder.Workspace
	builds   map[uuid.UUID]coder.Build
	params   map[uuid.UUID][]coder.Parameter
}

func (f *fakeCoder) ValidateSession(ctx context.Context, token string) (coder.User, error) {
	u, ok := f.sessions[token]
	if !ok {
		return coder.User{}, coder.ErrUnauthorized
	}
	return u, nil
}
func (f *fakeCoder) Workspace(ctx context.Context, id uuid.UUID) (coder.Workspace, error) {
	w, ok := f.ws[id]
	if !ok {
		return coder.Workspace{}, coder.ErrNotFound
	}
	return w, nil
}
func (f *fakeCoder) Build(ctx context.Context, id uuid.UUID) (coder.Build, error) {
	b, ok := f.builds[id]
	if !ok {
		return coder.Build{}, coder.ErrNotFound
	}
	return b, nil
}
func (f *fakeCoder) BuildParameters(ctx context.Context, id uuid.UUID) ([]coder.Parameter, error) {
	p, ok := f.params[id]
	if !ok {
		return nil, coder.ErrNotFound
	}
	return p, nil
}

type env struct {
	public   *httptest.Server
	internal *httptest.Server
	st       *store.PG
	coder    *fakeCoder
	now      time.Time
}

func newEnv(t *testing.T) *env {
	t.Helper()
	st := testdb.Open(t)
	testdb.Truncate(t, st)
	ctx := context.Background()
	for _, p := range []model.Pool{
		{ID: model.PoolCPU, DisplayName: "CPU Pool", Open: true, GPUModel: "none"},
		{ID: model.PoolGPUStandard, DisplayName: "Standard GPU Pool", Open: true, GPUModel: "Tesla T4"},
		{ID: model.PoolGPUPremium, DisplayName: "Premium GPU Pool", Open: false,
			ClosedReason: "no premium hardware", GPUModel: "none"},
	} {
		if err := st.EnsurePool(ctx, p); err != nil {
			t.Fatal(err)
		}
	}
	now := time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC)
	fc := &fakeCoder{sessions: map[string]coder.User{}, ws: map[uuid.UUID]coder.Workspace{},
		builds: map[uuid.UUID]coder.Build{}, params: map[uuid.UUID][]coder.Parameter{}}
	s := &httpapi.Server{
		Store: st, Coder: fc,
		Tokens: map[string]string{runtimeToken: "runtime", storageToken: "storage", provisionerToken: "provisioner"},
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)),
		Now:    func() time.Time { return now },
	}
	pub := httptest.NewServer(s.PublicHandler())
	intern := httptest.NewServer(s.InternalHandler())
	t.Cleanup(pub.Close)
	t.Cleanup(intern.Close)
	return &env{public: pub, internal: intern, st: st, coder: fc, now: now}
}

func (e *env) login(t *testing.T, u coder.User) string {
	t.Helper()
	token := "session-" + u.ID.String()
	e.coder.sessions[token] = u
	return token
}

func (e *env) userDo(t *testing.T, method, path, session string, body any) (int, []byte) {
	t.Helper()
	return e.do(t, e.public.URL+path, method, session, "", body)
}

func (e *env) serviceDo(t *testing.T, method, path, token string, body any) (int, []byte) {
	t.Helper()
	return e.do(t, e.internal.URL+path, method, "", token, body)
}

func (e *env) do(t *testing.T, url, method, session, serviceToken string, body any) (int, []byte) {
	t.Helper()
	var raw []byte
	if body != nil {
		var err error
		raw, err = json.Marshal(body)
		if err != nil {
			t.Fatal(err)
		}
	}
	req, err := http.NewRequest(method, url, bytes.NewReader(raw))
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("Content-Type", "application/json")
	if session != "" {
		req.Header.Set("Coder-Session-Token", session)
	}
	if serviceToken != "" {
		req.Header.Set("Authorization", "Bearer "+serviceToken)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, out
}

func readyHome(t *testing.T, st *store.PG, id uuid.UUID) {
	t.Helper()
	h, err := st.GetHome(context.Background(), id)
	if err != nil {
		t.Fatal(err)
	}
	h.Status = model.HomeReady
	limit := int64(10 << 30)
	h.HardLimitBytes = &limit
	h.Enforce = "project_quota"
	if _, err := st.UpdateHome(context.Background(), *h, uuid.Nil); err != nil {
		t.Fatal(err)
	}
}

func TestNoSessionIsRejected(t *testing.T) {
	e := newEnv(t)
	code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", "", nil)
	if code != http.StatusUnauthorized {
		t.Fatalf("status = %d, want 401", code)
	}
}

func TestSessionResolvesSubjectAndAdminFlag(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	token := e.login(t, coder.User{ID: u, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil)
	if code != http.StatusOK {
		t.Fatalf("me: %d %s", code, body)
	}
	var me struct {
		Subject model.Subject `json:"subject"`
	}
	_ = json.Unmarshal(body, &me)
	if me.Subject.CoderUserID != u || me.Subject.IsAdmin {
		t.Fatalf("subject = %+v", me.Subject)
	}

	// A Coder owner is not automatically a platform administrator.
	if err := e.st.BootstrapAdmin(context.Background(), u, "alice"); err != nil {
		t.Fatal(err)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil)
	_ = json.Unmarshal(body, &me)
	if code != http.StatusOK || !me.Subject.IsAdmin {
		t.Fatalf("bootstrapped admin not reflected: %d %+v", code, me.Subject)
	}
}

// B02 regression: a normal browser session must never reach the internal API,
// in particular not another user's snapshot or usage.
func TestSessionCannotReachInternalAPI(t *testing.T) {
	e := newEnv(t)
	victim := uuid.New()
	session := e.login(t, coder.User{ID: victim, Username: "victim", Status: "active"})
	// Same token on the internal listener: no Bearer, so it must be refused.
	code, body := e.do(t, e.internal.URL+"/internal/v1/runtime/desired-state",
		"GET", session, "", nil)
	if code != http.StatusUnauthorized {
		t.Fatalf("session on internal listener = %d, want 401: %s", code, body)
	}
	// A session token used as a Bearer must not be accepted either.
	code, _ = e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", session, nil)
	if code != http.StatusUnauthorized {
		t.Fatalf("session as bearer = %d, want 401", code)
	}
	// The public listener has no internal routes at all.
	code, _ = e.userDo(t, "GET", "/internal/v1/runtime/desired-state", session, nil)
	if code != http.StatusNotFound {
		t.Fatalf("internal route on public listener = %d, want 404", code)
	}
}

// B02: roles are enforced per endpoint.
func TestServiceRolesAreEnforced(t *testing.T) {
	e := newEnv(t)
	// Storage may not read desired-state.
	code, _ := e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", storageToken, nil)
	if code != http.StatusForbidden {
		t.Fatalf("storage on desired-state = %d, want 403", code)
	}
	// Provisioner may not release a workspace.
	code, _ = e.serviceDo(t, "POST", "/internal/v1/workspaces/"+uuid.NewString()+"/released", provisionerToken, nil)
	if code != http.StatusForbidden {
		t.Fatalf("provisioner on released = %d, want 403", code)
	}
	// Runtime may not claim storage tasks.
	code, _ = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", runtimeToken, nil)
	if code != http.StatusForbidden {
		t.Fatalf("runtime on claim = %d, want 403", code)
	}
}

func TestSameUserTwoWorkspacesAndSpecUpdate(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, u)
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{
		CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 6, Revision: 1,
	}, e.now); err != nil {
		t.Fatal(err)
	}
	tpl := uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}

	admit := func(ws, build uuid.UUID, cpu int64, transition string) (int, []byte) {
		e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: ws, TemplateVersionID: uuid.New(),
			Transition: transition}
		e.coder.ws[ws] = coder.Workspace{ID: ws, OwnerID: u, TemplateID: tpl, Name: "ws-" + ws.String()[:4]}
		e.coder.params[build] = []coder.Parameter{
			{Name: "cpu", Value: strconvI(cpu)},
			{Name: "memory", Value: "2"},
			{Name: "gpu_count", Value: "0"},
			{Name: "scratch_gib", Value: "0"},
		}
		tv := e.coder.builds[build].TemplateVersionID
		return e.serviceDo(t, "POST", "/internal/v1/workspaces/admit", provisionerToken, map[string]any{
			"api_version": "lab.internal/v1", "kind": "WorkspaceAdmitRequest",
			"coder_user_id": u, "workspace_id": ws, "template_id": tpl,
			"template_version_id": tv, "build_id": build, "transition": transition,
		})
	}

	ws1, ws2 := uuid.New(), uuid.New()
	if code, body := admit(ws1, uuid.New(), 1000, "create"); code != http.StatusOK {
		t.Fatalf("first workspace: %d %s", code, body)
	}
	// A second workspace for the same user must be allowed (B05).
	if code, body := admit(ws2, uuid.New(), 1000, "create"); code != http.StatusOK {
		t.Fatalf("second workspace: %d %s", code, body)
	}
	// A legal spec update on the same workspace must not be a permanent conflict.
	if code, body := admit(ws1, uuid.New(), 2000, "update"); code != http.StatusOK {
		t.Fatalf("spec update: %d %s", code, body)
	}
}

func strconvI(v int64) string {
	if v%1000 == 0 {
		return strconv.FormatInt(v/1000, 10)
	}
	return strconv.FormatInt(v, 10) + "m"
}

func TestStorageTaskRoundTrip(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO storage_tasks (task_id, coder_user_id, namespace, quota_bytes)
		VALUES ($1,$2,$3,$4)`, uuid.New(), u, model.NamespaceFor(u), int64(10<<30)); err != nil {
		t.Fatal(err)
	}
	code, body := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken, map[string]any{})
	if code != http.StatusOK {
		t.Fatalf("claim: %d %s", code, body)
	}
	var claimed struct {
		Task *model.StorageTask `json:"task"`
	}
	_ = json.Unmarshal(body, &claimed)
	if claimed.Task == nil {
		t.Fatalf("no task claimed: %s", body)
	}
	limit := int64(10 << 30)
	code, body = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/"+claimed.Task.TaskID.String()+"/report", storageToken,
		map[string]any{"status": "READY", "claim": model.HomeClaim(u), "volume": "pv-1",
			"uid": 10001, "gid": 10001, "project_id": 42,
			"hard_limit_bytes": limit, "enforce": "project_quota"})
	if code != http.StatusOK {
		t.Fatalf("report: %d %s", code, body)
	}
	home, err := e.st.GetHome(ctx, u)
	if err != nil || home.Status != model.HomeReady || !home.Configured() {
		t.Fatalf("home = %+v %v", home, err)
	}
	// Replaying the report is idempotent.
	code, _ = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/"+claimed.Task.TaskID.String()+"/report", storageToken,
		map[string]any{"status": "READY", "claim": model.HomeClaim(u), "volume": "pv-1",
			"hard_limit_bytes": limit, "enforce": "project_quota"})
	if code != http.StatusOK {
		t.Fatalf("replay report = %d", code)
	}
}
