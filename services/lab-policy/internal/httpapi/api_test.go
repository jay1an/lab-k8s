package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

var secret = []byte("test-secret-test-secret-test-secret-1234")

type env struct {
	srv  *httptest.Server
	st   *store.PG
	v    *auth.Verifier
	now  time.Time
}

func newEnv(t *testing.T) *env {
	t.Helper()
	ctx := context.Background()
	st := testdb.Open(t)
	testdb.Truncate(t, st)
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
	verifier := auth.NewVerifier(secret, 5*time.Minute).WithClock(func() time.Time { return now })
	s := &httpapi.Server{
		Store: st, Verifier: verifier,
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)),
		Now:    func() time.Time { return now },
	}
	srv := httptest.NewServer(s.Handler())
	t.Cleanup(srv.Close)
	return &env{srv: srv, st: st, v: verifier, now: now}
}

type caller struct {
	subject uuid.UUID
	admin   bool
	service string
}

func (e *env) do(t *testing.T, method, path string, c caller, body any) (int, []byte) {
	t.Helper()
	var raw []byte
	if body != nil {
		var err error
		raw, err = json.Marshal(body)
		if err != nil {
			t.Fatal(err)
		}
	}
	req, err := http.NewRequest(method, e.srv.URL+path, bytes.NewReader(raw))
	if err != nil {
		t.Fatal(err)
	}
	ts := e.now.Format(time.RFC3339)
	nonce := uuid.NewString()
	admin := "0"
	if c.admin {
		admin = "1"
	}
	sig := e.v.Sign(method, path, ts, nonce, c.subject.String(), c.service, admin, raw)
	req.Header.Set("X-Lab-Subject", c.subject.String())
	req.Header.Set("X-Lab-Subject-Name", "user-"+c.subject.String()[:8])
	req.Header.Set("X-Lab-Admin", admin)
	req.Header.Set("X-Lab-Service", c.service)
	req.Header.Set("X-Lab-Timestamp", ts)
	req.Header.Set("X-Lab-Nonce", nonce)
	req.Header.Set("X-Lab-Signature", sig)
	req.Header.Set("Content-Type", "application/json")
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

func makeAdmin(t *testing.T, st *store.PG, id uuid.UUID) {
	t.Helper()
	if _, err := st.Pool().Exec(context.Background(),
		`UPDATE subjects SET is_admin=true WHERE coder_user_id=$1`, id); err != nil {
		t.Fatal(err)
	}
}

func TestUnsignedRequestIsRejected(t *testing.T) {
	e := newEnv(t)
	resp, err := http.Get(e.srv.URL + "/api/v2/lab/platform/me")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusUnauthorized {
		t.Fatalf("status = %d, want 401", resp.StatusCode)
	}
}

func TestMeCreatesSafeDefaultSubject(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	code, body := e.do(t, "GET", "/api/v2/lab/platform/me", caller{subject: u}, nil)
	if code != http.StatusOK {
		t.Fatalf("status = %d body=%s", code, body)
	}
	var out struct {
		Subject model.Subject `json:"subject"`
		Home    model.Home    `json:"home"`
	}
	_ = json.Unmarshal(body, &out)
	if out.Subject.Tier != model.TierBasic || out.Subject.IsAdmin {
		t.Fatalf("unsafe defaults: %+v", out.Subject)
	}
	if out.Home.Status != model.HomeNotConfigured {
		t.Fatalf("home = %+v", out.Home)
	}
}

func TestUserCannotReadAnotherUsersRequest(t *testing.T) {
	e := newEnv(t)
	alice, bob := uuid.New(), uuid.New()
	if _, err := e.st.EnsureSubject(context.Background(), alice, "alice", ""); err != nil {
		t.Fatal(err)
	}
	// Force a GPU request for alice.
	req, _, err := e.st.CreateRequest(context.Background(), store.CreateRequestInput{
		SubjectID: alice, Pool: model.PoolGPUStandard, Spec: model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1},
		DurationSeconds: 3600, Reason: "gpu", Now: e.now,
	})
	if err != nil {
		t.Fatal(err)
	}
	code, _ := e.do(t, "GET", "/api/v2/lab/platform/requests/"+req.ID.String(), caller{subject: bob}, nil)
	if code != http.StatusNotFound {
		t.Fatalf("status = %d, want 404 to avoid leaking existence", code)
	}
}

func TestAdvancedTierIsNotAdmin(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	if _, err := e.st.EnsureSubject(context.Background(), u, "advanced-user", ""); err != nil {
		t.Fatal(err)
	}
	advanced := model.TierAdvanced
	if _, _, err := e.st.UpdateSubject(context.Background(), u, uuid.New(),
		store.SubjectPatch{Tier: &advanced, Reason: "test"}, e.now); err != nil {
		t.Fatal(err)
	}
	code, body := e.do(t, "GET", "/api/v2/lab/platform/admin/users", caller{subject: u}, nil)
	if code != http.StatusForbidden {
		t.Fatalf("advanced user got %d on an admin route: %s", code, body)
	}
}

func TestFullApprovalFlowAndLedger(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	alice, admin := uuid.New(), uuid.New()
	if _, err := e.st.EnsureSubject(ctx, alice, "alice", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, admin, "admin", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, alice)
	makeAdmin(t, e.st, admin)

	// Alice asks for premium GPU, which is closed for lack of hardware, and for
	// a standard GPU, which basic tier may only use with a grant.
	code, body := e.do(t, "POST", "/api/v2/lab/platform/requests", caller{subject: alice}, map[string]any{
		"pool": "gpu-standard",
		"spec": map[string]any{"cpu_millicores": 4000, "memory_bytes": 16 << 30, "gpu_standard": 1},
		"duration_seconds": 3600,
		"reason":           "training",
	})
	if code != http.StatusCreated {
		t.Fatalf("create request: %d %s", code, body)
	}
	var req model.AccessRequest
	_ = json.Unmarshal(body, &req)

	// Self approval is refused.
	code, _ = e.do(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve",
		caller{subject: alice}, map[string]any{
			"valid_from": e.now.Format(time.RFC3339), "valid_until": e.now.Add(time.Hour).Format(time.RFC3339),
			"reason": "self",
		})
	if code != http.StatusForbidden {
		t.Fatalf("self approval status = %d, want 403", code)
	}

	code, body = e.do(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve",
		caller{subject: admin, admin: true}, map[string]any{
			"valid_from": e.now.Format(time.RFC3339), "valid_until": e.now.Add(time.Hour).Format(time.RFC3339),
			"reason": "ok",
		})
	if code != http.StatusOK {
		t.Fatalf("approve: %d %s", code, body)
	}

	// Admission now succeeds and returns a reservation.
	tpl := uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolGPUStandard); err != nil {
		t.Fatal(err)
	}
	intent := uuid.New()
	ws := uuid.New()
	code, body = e.do(t, "POST", "/api/v2/lab/platform/internal/v1/admission/workspace-build",
		caller{subject: alice, service: "policy-bridge"}, map[string]any{
			"subject_id": alice, "workspace_id": ws, "transition": "create",
			"template_id": tpl, "template_version_id": uuid.New(),
			"spec":          map[string]any{"cpu_millicores": 4000, "memory_bytes": 16 << 30, "gpu_standard": 1},
			"build_intent_id": intent,
		})
	if code != http.StatusOK {
		t.Fatalf("admit: %d %s", code, body)
	}
	var dec struct {
		Reservation model.Reservation `json:"reservation"`
	}
	_ = json.Unmarshal(body, &dec)

	code, body = e.do(t, "POST", "/api/v2/lab/platform/internal/v1/reservations/"+dec.Reservation.ID.String()+"/commit",
		caller{subject: alice, service: "policy-bridge"}, map[string]any{
			"build_id": uuid.New(), "workspace_id": ws,
		})
	if code != http.StatusOK {
		t.Fatalf("commit: %d %s", code, body)
	}

	code, body = e.do(t, "GET", "/api/v2/lab/platform/me", caller{subject: alice}, nil)
	if code != http.StatusOK {
		t.Fatalf("me: %d", code)
	}
	var me struct {
		Usage struct {
			Usage struct {
				CPUMillicores int64 `json:"cpu_millicores"`
				GPUStandard   int64 `json:"gpu_standard"`
			} `json:"usage"`
		} `json:"usage"`
	}
	_ = json.Unmarshal(body, &me)
	if me.Usage.Usage.CPUMillicores != 4000 || me.Usage.Usage.GPUStandard != 1 {
		t.Fatalf("ledger not reflected in /me: %s", body)
	}

	// Replaying the consumed grant for a second workspace must not work: a
	// one-use grant is exhausted once committed.
	code, body = e.do(t, "POST", "/api/v2/lab/platform/internal/v1/admission/workspace-build",
		caller{subject: alice, service: "policy-bridge"}, map[string]any{
			"subject_id": alice, "workspace_id": uuid.New(), "transition": "create",
			"template_id": tpl, "template_version_id": uuid.New(),
			"spec":          map[string]any{"cpu_millicores": 1000, "memory_bytes": 1 << 30, "gpu_standard": 1},
			"build_intent_id": uuid.New(),
		})
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("grant replay status = %d, want 422: %s", code, body)
	}
	var replay struct {
		Code string `json:"code"`
		Details map[string]any `json:"details"`
	}
	_ = json.Unmarshal(body, &replay)
	if replay.Code != "APPROVAL_REQUIRED" || replay.Details["reason"] != "grant_exhausted" {
		t.Fatalf("grant replay must be reported as exhausted: %s", body)
	}
}

func TestPremiumPoolIsReportedClosed(t *testing.T) {
	e := newEnv(t)
	code, body := e.do(t, "GET", "/api/v2/lab/platform/pools", caller{subject: uuid.New()}, nil)
	if code != http.StatusOK {
		t.Fatalf("pools: %d", code)
	}
	var out struct {
		Items []model.Pool `json:"items"`
	}
	_ = json.Unmarshal(body, &out)
	for _, p := range out.Items {
		if p.ID == model.PoolGPUPremium {
			if p.Open || p.ClosedReason == "" {
				t.Fatalf("premium pool must be closed with a reason: %+v", p)
			}
			return
		}
	}
	t.Fatal("premium pool missing from the response")
}

func TestGrantExpiryIsReportedAsGrantExpired(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	alice, admin := uuid.New(), uuid.New()
	_, _ = e.st.EnsureSubject(ctx, alice, "alice", "")
	_, _ = e.st.EnsureSubject(ctx, admin, "admin", "")
	readyHome(t, e.st, alice)
	makeAdmin(t, e.st, admin)
	tpl := uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolGPUStandard); err != nil {
		t.Fatal(err)
	}
	req, _, err := e.st.CreateRequest(ctx, store.CreateRequestInput{
		SubjectID: alice, Pool: model.PoolGPUStandard,
		Spec: model.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1},
		DurationSeconds: 3600, Reason: "gpu", Now: e.now.Add(-3 * time.Hour),
	})
	if err != nil {
		t.Fatal(err)
	}
	_, _, err = e.st.ApproveRequest(ctx, store.ApproveInput{
		RequestID: req.ID, ActorID: admin, ValidFrom: e.now.Add(-2 * time.Hour),
		ValidUntil: e.now.Add(-time.Hour), Reason: "past", Now: e.now.Add(-2 * time.Hour),
	})
	if err != nil {
		t.Fatal(err)
	}
	code, body := e.do(t, "POST", "/api/v2/lab/platform/internal/v1/admission/workspace-build",
		caller{subject: alice, service: "policy-bridge"}, map[string]any{
			"subject_id": alice, "workspace_id": uuid.New(), "transition": "start",
			"template_id": tpl, "template_version_id": uuid.New(),
			"spec":          map[string]any{"cpu_millicores": 4000, "memory_bytes": 16 << 30, "gpu_standard": 1},
			"build_intent_id": uuid.New(),
		})
	if code != http.StatusConflict {
		t.Fatalf("status = %d, want 409: %s", code, body)
	}
	var errBody struct {
		Code string `json:"code"`
	}
	_ = json.Unmarshal(body, &errBody)
	if errBody.Code != "GRANT_EXPIRED" {
		t.Fatalf("code = %q, want GRANT_EXPIRED", errBody.Code)
	}
}
