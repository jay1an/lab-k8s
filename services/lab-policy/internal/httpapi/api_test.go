package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"strconv"
	"strings"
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
	sessions  map[string]coder.User
	ws        map[uuid.UUID]coder.Workspace
	builds    map[uuid.UUID]coder.Build
	params    map[uuid.UUID][]coder.Parameter
	templates map[uuid.UUID]coder.TemplateVersion
	// R53: optional read-only catalog fixtures. Tests that do not set them
	// keep all older fake behaviour unchanged.
	templateCatalog map[uuid.UUID]coder.Template
	richParams      map[uuid.UUID][]coder.RichParameter
	templateVars    map[uuid.UUID][]coder.TemplateVariable
	templateErrors  map[uuid.UUID]error
	richErrors      map[uuid.UUID]error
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
func (f *fakeCoder) WorkspaceIncludingDeleted(ctx context.Context, id uuid.UUID) (coder.Workspace, error) {
	return f.Workspace(ctx, id)
}
func (f *fakeCoder) Build(ctx context.Context, id uuid.UUID) (coder.Build, error) {
	b, ok := f.builds[id]
	if !ok {
		return coder.Build{}, coder.ErrNotFound
	}
	return b, nil
}
func (f *fakeCoder) TemplateVersion(ctx context.Context, id uuid.UUID) (coder.TemplateVersion, error) {
	tv, ok := f.templates[id]
	if !ok {
		return coder.TemplateVersion{}, coder.ErrNotFound
	}
	return tv, nil
}
func (f *fakeCoder) Template(ctx context.Context, id uuid.UUID) (coder.Template, error) {
	if f.templateErrors != nil {
		if err := f.templateErrors[id]; err != nil {
			return coder.Template{}, err
		}
	}
	if f.templateCatalog != nil {
		if t, ok := f.templateCatalog[id]; ok {
			return t, nil
		}
	}
	for _, tv := range f.templates {
		if tv.TemplateID == id {
			return coder.Template{ID: id, ActiveVersionID: tv.ID}, nil
		}
	}
	return coder.Template{}, coder.ErrNotFound
}
func (f *fakeCoder) TemplateVersionRichParameters(ctx context.Context, id uuid.UUID) ([]coder.RichParameter, error) {
	if f.richErrors != nil {
		if err := f.richErrors[id]; err != nil {
			return nil, err
		}
	}
	if f.richParams != nil {
		if p, ok := f.richParams[id]; ok {
			return p, nil
		}
	}
	return []coder.RichParameter{}, nil
}
func (f *fakeCoder) BuildParameters(ctx context.Context, id uuid.UUID) ([]coder.Parameter, error) {
	p, ok := f.params[id]
	if !ok {
		return nil, coder.ErrNotFound
	}
	return p, nil
}

type env struct {
	srv      *httpapi.Server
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
	if _, err := st.Pool().Exec(ctx, `INSERT INTO ssd_backends
		(backend_id,node,mountpoint,storage_root,filesystem_uuid,uid,gid,project_id,inode_limit,
		 backup_profile_id,capacity_bytes,committed_bytes,verified,updated_at)
		VALUES ('test-ssd-a','test-node-a','/data','/data/lab-ssd','11111111-1111-4111-8111-111111111111',
		 10001,10001,100001,1000000,'test-nas',1099511627776,0,true,now()) ON CONFLICT (backend_id) DO NOTHING`); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `INSERT INTO gpu_types (type_id,vendor,product_name,memory_bytes,nominal_memory_bytes,visible_memory_bytes,tier,whole_card,
		schedulable,capacity_known,node_selectors_verified,total,available,node_selector,observed_at)
		VALUES ('test-t4-16gb','NVIDIA','Test T4',16106127360,17179869184,16106127360,'standard',true,true,true,true,4,4,'{"lab.example/gpu-model":"Tesla-T4"}'::jsonb, now())
		ON CONFLICT (type_id) DO NOTHING`); err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC)
	fc := &fakeCoder{sessions: map[string]coder.User{}, ws: map[uuid.UUID]coder.Workspace{},
		builds: map[uuid.UUID]coder.Build{}, params: map[uuid.UUID][]coder.Parameter{}, templates: map[uuid.UUID]coder.TemplateVersion{},
		templateCatalog: map[uuid.UUID]coder.Template{}, richParams: map[uuid.UUID][]coder.RichParameter{}, templateVars: map[uuid.UUID][]coder.TemplateVariable{},
		templateErrors: map[uuid.UUID]error{}, richErrors: map[uuid.UUID]error{}}
	s := &httpapi.Server{
		Store: st, Coder: fc,
		Tokens:                map[string]string{runtimeToken: "runtime", storageToken: "storage", provisionerToken: "provisioner"},
		CSRFKey:               []byte("test-csrf-key-0123456789abcdef0123"),
		AllowedOrigins:        []string{"https://lab.example"},
		Logger:                slog.New(slog.NewTextHandler(io.Discard, nil)),
		HomeBackupTarget:      os.Getenv("LAB_HOME_BACKUP_TARGET"),
		ApprovedOfflineImages: []string{"lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"},
		Now:                   func() time.Time { return now },
	}
	pub := httptest.NewServer(s.PublicHandler())
	intern := httptest.NewServer(s.InternalHandler())
	t.Cleanup(pub.Close)
	t.Cleanup(intern.Close)
	return &env{srv: s, public: pub, internal: intern, st: st, coder: fc, now: now}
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
	// r31j-home: complete trusted NFS-compatible Home facts for Decision tests.
	if _, err := st.Pool().Exec(context.Background(), `UPDATE homes SET uid=10001,gid=10001,
		project_id=100001,volume_name=$2,claim=$3,backend_kind='nfs' WHERE coder_user_id=$1`,
		id, "lab-home-"+strings.ReplaceAll(id.String(), "-", ""), model.HomeClaim(id)); err != nil {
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
	// Stop confirmation precedes the next build; it must not borrow live capacity.
	live, err := e.st.LiveReservationFor(ctx, ws1)
	if err != nil || live == nil {
		t.Fatalf("live reservation: %v", err)
	}
	if _, err := e.st.ReleaseReservation(ctx, live.ID, model.ReleaseClientCancelled, e.now); err != nil {
		t.Fatal(err)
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
	task := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	limit := int64(10 << 30)
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO storage_tasks (task_id, coder_user_id, namespace, quota_bytes)
		VALUES ($1,$2,$3,$4)`, task, u, model.NamespaceFor(u), limit); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='PROVISIONING', provision_task_id=$2,
		hard_limit_bytes=$3 WHERE coder_user_id=$1`, u, task, limit); err != nil {
		t.Fatal(err)
	}
	// A task is not claimable before the namespace is projected, and a worker id
	// is mandatory under the v1.1 contract.
	code, body := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken, map[string]any{})
	if code != http.StatusBadRequest {
		t.Fatalf("claim without worker_id: %d %s", code, body)
	}
	code, body = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken,
		map[string]any{"worker_id": "test-worker"})
	if code != http.StatusOK || !bytes.Contains(body, []byte(`"task":null`)) {
		t.Fatalf("claim before namespace ready: %d %s", code, body)
	}
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{
		CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 4, Revision: 2,
	}, e.now); err != nil {
		t.Fatal(err)
	}
	code, body = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken,
		map[string]any{"worker_id": "test-worker"})
	if code != http.StatusOK {
		t.Fatalf("claim: %d %s", code, body)
	}
	var claimed struct {
		Task *model.StorageTask `json:"task"`
	}
	_ = json.Unmarshal(body, &claimed)
	if claimed.Task == nil || claimed.Task.LeaseID == uuid.Nil || claimed.Task.WorkerID != "test-worker" {
		t.Fatalf("claim lacks lease fencing: %s", body)
	}
	report := map[string]any{
		"task_id": task, "coder_user_id": u, "namespace": model.NamespaceFor(u),
		"attempt": claimed.Task.Attempt, "lease_id": claimed.Task.LeaseID, "worker_id": "test-worker",
		"status": "READY", "claim": model.HomeClaim(u),
		"volume": "lab-home-" + strings.ReplaceAll(u.String(), "-", ""),
		"uid":    10001, "gid": 10001, "project_id": 100001,
		"hard_limit_bytes": limit, "enforce": "project-quota",
		"namespace_ready": true, "home_ready": true,
		"export_verified": true, "export_state": "STATIC",
	}
	path := "/internal/v1/storage/tasks/" + task.String() + "/report"
	code, body = e.serviceDo(t, "POST", path, storageToken, report)
	if code != http.StatusOK {
		t.Fatalf("report: %d %s", code, body)
	}
	home, err := e.st.GetHome(ctx, u)
	if err != nil || home.Status != model.HomeReady || !home.Configured() {
		t.Fatalf("home = %+v %v", home, err)
	}
	// Replaying the identical report is idempotent.
	code, body = e.serviceDo(t, "POST", path, storageToken, report)
	if code != http.StatusOK {
		t.Fatalf("replay: %d %s", code, body)
	}
	// Same status but another identity must conflict, not overwrite.
	changed := map[string]any{}
	for key, value := range report {
		changed[key] = value
	}
	changed["volume"] = "lab-home-00000000000000000000000000000000"
	code, body = e.serviceDo(t, "POST", path, storageToken, changed)
	if code != http.StatusConflict {
		t.Fatalf("conflicting identity accepted: %d %s", code, body)
	}
	// An incomplete READY report is refused.
	code, body = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/"+task.String()+"/report", storageToken,
		map[string]any{"status": "READY", "hard_limit_bytes": limit, "enforce": "project-quota"})
	if code != http.StatusBadRequest && code != http.StatusConflict {
		t.Fatalf("incomplete READY accepted: %d %s", code, body)
	}
}

func TestDecideAndDesiredStateOverHTTP(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, u)
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{
		CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 6, Revision: 3,
	}, e.now); err != nil {
		t.Fatal(err)
	}

	// Establish the trusted chain the decision requires.
	tpl := uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	wsID := uuid.New()
	buildID := uuid.New()
	e.coder.builds[buildID] = coder.Build{ID: buildID, WorkspaceID: wsID, TemplateVersionID: uuid.New()}
	e.coder.ws[wsID] = coder.Workspace{ID: wsID, OwnerID: u, TemplateID: tpl, Name: "ws"}
	e.coder.params[buildID] = []coder.Parameter{
		{Name: "cpu", Value: "1"}, {Name: "memory", Value: "1"},
		{Name: "gpu_count", Value: "0"}, {Name: "scratch_gib", Value: "0"},
	}
	code, body := e.serviceDo(t, "POST", "/internal/v1/workspaces/admit", provisionerToken, map[string]any{
		"api_version": "lab.internal/v1", "kind": "WorkspaceAdmitRequest",
		"coder_user_id": u, "workspace_id": wsID, "template_id": tpl,
		"template_version_id": e.coder.builds[buildID].TemplateVersionID,
		"build_id":            buildID, "transition": "create",
	})
	if code != http.StatusOK {
		t.Fatalf("admit: %d %s", code, body)
	}
	var admitted struct {
		Reservation struct {
			ID uuid.UUID `json:"id"`
		} `json:"reservation"`
	}
	_ = json.Unmarshal(body, &admitted)
	if _, err := e.st.CommitReservation(ctx, admitted.Reservation.ID, buildID, wsID, e.now); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RegisterBindingRevision(ctx, model.WorkspaceBinding{
		WorkspaceID: wsID, CoderUserID: u, TemplateID: tpl, TemplateVersionID: e.coder.builds[buildID].TemplateVersionID,
		Namespace: model.NamespaceFor(u), Pool: model.PoolCPU,
		Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, ReservationID: admitted.Reservation.ID,
		BuildID: &buildID, RegisteredAt: e.now,
	}); err != nil {
		t.Fatal(err)
	}

	// A W3-shaped admission question.
	code, body = e.serviceDo(t, "POST", "/internal/v1/admission/decide", runtimeToken, map[string]any{
		"api_version": "lab.internal/v1", "kind": "AdmissionDecisionRequest",
		"subject": map[string]any{"user_id": u, "namespace": model.NamespaceFor(u), "workspace_id": wsID.String(), "build_id": buildID, "reservation_id": admitted.Reservation.ID, "spec_revision": 1},
		"request": map[string]any{"uid": "x", "operation": "CREATE", "kind": "Deployment", "name": "ws",
			"pool": "cpu", "cpu_millicores": 1000, "memory_bytes": 1 << 30,
			"ephemeral_storage_bytes": 0, "gpu_count": 0, "containers": 1, "init_containers": 0},
	})
	if code != http.StatusOK {
		t.Fatalf("decide: %d %s", code, body)
	}
	var dec struct {
		Allow       bool           `json:"allow"`
		Constraints map[string]any `json:"constraints"`
	}
	_ = json.Unmarshal(body, &dec)
	if !dec.Allow || dec.Constraints["max_cpu_millicores"] == nil {
		t.Fatalf("decision = %s", body)
	}

	// A GPU request without a grant must be refused with APPROVAL_REQUIRED.
	code, body = e.serviceDo(t, "POST", "/internal/v1/admission/decide", runtimeToken, map[string]any{
		"api_version": "lab.internal/v1", "kind": "AdmissionDecisionRequest",
		"subject": map[string]any{"user_id": u, "namespace": model.NamespaceFor(u), "workspace_id": wsID.String(), "build_id": buildID, "reservation_id": admitted.Reservation.ID, "spec_revision": 1},
		"request": map[string]any{"uid": "y", "operation": "CREATE", "kind": "Deployment", "name": "ws",
			"pool": "gpu-standard", "cpu_millicores": 2000, "memory_bytes": 1 << 30,
			"ephemeral_storage_bytes": 0, "gpu_count": 1, "containers": 1, "init_containers": 0},
	})
	var denied struct {
		Allow bool   `json:"allow"`
		Code  string `json:"code"`
	}
	_ = json.Unmarshal(body, &denied)
	// An unapproved GPU request is always denied. A CPU-only binding is
	// rejected by the spec cap first, which is the stronger reason; either
	// denial code is acceptable, but allow must never be true.
	if denied.Allow {
		t.Fatalf("gpu decision was allowed: %s", body)
	}
	if denied.Code != "APPROVAL_REQUIRED" && denied.Code != "ACCESS_DENIED" {
		t.Fatalf("gpu decision = %s", body)
	}

	// The batch snapshot carries the zero GPU projection explicitly.
	code, body = e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil)
	if code != http.StatusOK {
		t.Fatalf("desired-state: %d %s", code, body)
	}
	var ds map[string]any
	_ = json.Unmarshal(body, &ds)
	users, _ := ds["users"].([]any)
	if len(users) != 1 {
		t.Fatalf("desired-state users = %v", ds["users"])
	}
	quota := users[0].(map[string]any)["quota"].(map[string]any)
	if _, ok := quota["gpu_total"]; !ok {
		t.Fatalf("gpu_total must be explicit even when zero: %v", quota)
	}
}

func TestIncompleteObservationIsRejected(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	if _, err := e.st.EnsureSubject(context.Background(), u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	code, body := e.serviceDo(t, "POST", "/internal/v1/runtime/observations", runtimeToken, map[string]any{
		"api_version": "lab.internal/v1", "kind": "ObservationReport",
		"observations": []map[string]any{{
			"workspace_id": uuid.New(), "coder_user_id": u, "namespace": model.NamespaceFor(u),
			"kind": "pod", "name": "ws-1", "state": "running", "observed_at": e.now,
		}},
	})
	if code != http.StatusAccepted {
		t.Fatalf("observations: %d %s", code, body)
	}
	var ack struct {
		Accepted int `json:"accepted"`
		Rejected []struct {
			Reason string `json:"reason"`
		} `json:"rejected"`
	}
	_ = json.Unmarshal(body, &ack)
	if ack.Accepted != 0 || len(ack.Rejected) != 1 {
		t.Fatalf("partial evidence must be rejected: %s", body)
	}
}

func TestDifferentBuildsDoNotShareReservation(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, u)
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{
		CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 1, Revision: 1,
	}, e.now); err != nil {
		t.Fatal(err)
	}
	tpl := uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	ws := uuid.New()
	admit := func(build uuid.UUID) string {
		tv := uuid.New()
		e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: ws, TemplateVersionID: tv, Transition: "start"}
		e.coder.ws[ws] = coder.Workspace{ID: ws, OwnerID: u, TemplateID: tpl, Name: "ws"}
		e.coder.params[build] = []coder.Parameter{
			{Name: "cpu", Value: "1"}, {Name: "memory", Value: "1"},
			{Name: "gpu_count", Value: "0"}, {Name: "scratch_gib", Value: "0"},
		}
		code, body := e.serviceDo(t, "POST", "/internal/v1/workspaces/admit", provisionerToken, map[string]any{
			"api_version": "lab.internal/v1", "kind": "WorkspaceAdmitRequest",
			"coder_user_id": u, "workspace_id": ws, "template_id": tpl,
			"template_version_id": tv, "build_id": build, "transition": "start",
		})
		if code != http.StatusOK {
			t.Fatalf("admit: %d %s", code, body)
		}
		var out struct {
			Reservation struct {
				ID string `json:"id"`
			} `json:"reservation"`
		}
		_ = json.Unmarshal(body, &out)
		return out.Reservation.ID
	}
	first := admit(uuid.New())
	firstID, err := uuid.Parse(first)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.ReleaseReservation(ctx, firstID, model.ReleaseClientCancelled, e.now); err != nil {
		t.Fatal(err)
	}
	second := admit(uuid.New())
	if first == second {
		t.Fatalf("two builds shared one reservation: %s", first)
	}
}

func registerTestSSDIdentity(t *testing.T, e *env, owner uuid.UUID) {
	t.Helper()
	if err := e.st.RegisterSSDIdentity(context.Background(), owner, "test-ssd-a", 10001, 10001, 100001, e.now); err != nil {
		t.Fatal(err)
	}
}

func testBackendEvidence() map[string]any {
	return map[string]any{
		"backend_id": "test-ssd-a", "node": "test-node-a", "mountpoint": "/data",
		"storage_root": "/data/lab-ssd", "filesystem_uuid": "11111111-1111-4111-8111-111111111111",
		"uid": 10001, "gid": 10001, "project_id": 100001,
		"quota_bytes": int64(1 << 40), "inode_limit": 1000000,
		"project_readback": map[string]any{"projectID": 100001, "inherit": true},
		"owner_readback":   map[string]any{"uid": 10001, "gid": 10001},
		"quota_readback":   map[string]any{"blocks": 1073741824, "softBlocks": 1073741824, "inodes": 1000000, "softInodes": 1000000},
		"export_state":     "READY",
	}
}

func testBindingPayload(t *testing.T, e *env, owner uuid.UUID, revision int64) map[string]any {
	t.Helper()
	space, err := e.st.GetSSDSpace(context.Background(), owner)
	if err != nil {
		t.Fatal(err)
	}
	backend, err := e.st.SSDBackendForSpace(context.Background(), space.SpaceID)
	if err != nil {
		t.Fatal(err)
	}
	uid := uuid.New()
	desired := int64(0)
	if space.DesiredBytes != nil {
		desired = *space.DesiredBytes
	}
	return map[string]any{"owner_id": owner, "revision": revision, "ready": true,
		"evidence": map[string]any{"space_id": space.SpaceID, "bound": true,
			"pv": space.PVName, "claim": space.Claim, "claim_ref_name": space.Claim,
			"claim_ref_namespace": space.Namespace, "pv_uid": uuid.New(), "pvc_uid": uid,
			"claim_ref_uid": uid, "server": backend.NFSServer, "share": space.StoragePath,
			"capacity_bytes": desired}}
}
