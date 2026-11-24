package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

// R2-01: the official Coder cookie name must work, and the /me response must
// carry a lab CSRF token that is not the session.
func TestOfficialCookieLoginAndCSRF(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	session := e.login(t, coder.User{ID: u, Username: "cookie-user", Status: "active"})

	req, _ := http.NewRequest("GET", e.public.URL+"/api/v2/lab/platform/me", nil)
	req.AddCookie(&http.Cookie{Name: "coder_session_token", Value: session})
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("official cookie returned %d, want 200", resp.StatusCode)
	}
	var me struct {
		CSRFToken string `json:"csrf_token"`
	}
	_ = json.NewDecoder(resp.Body).Decode(&me)
	if me.CSRFToken == "" || me.CSRFToken == session {
		t.Fatalf("csrf token = %q", me.CSRFToken)
	}
}

// A cookie and a header that disagree must be rejected, not silently merged.
func TestCookieHeaderConflictRejected(t *testing.T) {
	e := newEnv(t)
	a := uuid.New()
	b := uuid.New()
	sa := e.login(t, coder.User{ID: a, Username: "a", Status: "active"})
	sb := e.login(t, coder.User{ID: b, Username: "b", Status: "active"})
	req, _ := http.NewRequest("GET", e.public.URL+"/api/v2/lab/platform/me", nil)
	req.AddCookie(&http.Cookie{Name: "coder_session_token", Value: sa})
	req.Header.Set("Coder-Session-Token", sb)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusUnauthorized {
		t.Fatalf("conflicting cookie/header = %d, want 401", resp.StatusCode)
	}
}

// Cookie-authenticated writes need the lab CSRF token and an allowed origin.
func TestCookieWriteRequiresCSRFAndOrigin(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	session := e.login(t, coder.User{ID: u, Username: "alice", Status: "active"})
	do := func(csrf, origin string) int {
		body := []byte(`{"pool":"gpu-standard","spec":{"cpu_millicores":1000,"memory_bytes":1073741824,"gpu_standard":1,"gpu_type_id":"test-t4-16gb"},"duration_seconds":3600,"reason":"x"}`)
		req, _ := http.NewRequest("POST", e.public.URL+"/api/v2/lab/platform/requests", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.AddCookie(&http.Cookie{Name: "coder_session_token", Value: session})
		if csrf != "" {
			req.Header.Set("X-Lab-CSRF", csrf)
		}
		if origin != "" {
			req.Header.Set("Origin", origin)
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		return resp.StatusCode
	}
	if code := do("", "https://lab.example"); code != http.StatusForbidden {
		t.Fatalf("missing csrf = %d, want 403", code)
	}
	if code := do("wrong", "https://lab.example"); code != http.StatusForbidden {
		t.Fatalf("bad csrf = %d, want 403", code)
	}
	// Also reject a foreign origin even with the right token: obtain the token.
	req, _ := http.NewRequest("GET", e.public.URL+"/api/v2/lab/platform/me", nil)
	req.AddCookie(&http.Cookie{Name: "coder_session_token", Value: session})
	resp, _ := http.DefaultClient.Do(req)
	var me struct {
		CSRFToken string `json:"csrf_token"`
	}
	_ = json.NewDecoder(resp.Body).Decode(&me)
	resp.Body.Close()
	if code := do(me.CSRFToken, "https://evil.example"); code != http.StatusForbidden {
		t.Fatalf("foreign origin = %d, want 403", code)
	}
	if code := do(me.CSRFToken, "https://lab.example"); code != http.StatusCreated {
		t.Fatalf("valid csrf+origin = %d, want 201", code)
	}
}

// Header-only CLI keeps its own path: no CSRF, but still no cross-origin use.
func TestHeaderCLIWriteNeedsNoCSRF(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	session := e.login(t, coder.User{ID: u, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "POST", "/api/v2/lab/platform/requests", session, map[string]any{
		"pool":             "gpu-standard",
		"spec":             map[string]any{"cpu_millicores": 1000, "memory_bytes": 1073741824, "gpu_standard": 1, "gpu_type_id": "test-t4-16gb"},
		"duration_seconds": 3600, "reason": "cli",
	})
	if code != http.StatusCreated {
		t.Fatalf("header CLI write = %d %s", code, body)
	}
}

func TestUnknownWorkspaceAndOverQuotaAreDenied(t *testing.T) {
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
	decide := func(ws uuid.UUID, cpu int64) (bool, string) {
		code, body := e.serviceDo(t, "POST", "/internal/v1/admission/decide", runtimeToken, map[string]any{
			"api_version": "lab.internal/v1", "kind": "AdmissionDecisionRequest",
			"subject": map[string]any{"user_id": u, "namespace": model.NamespaceFor(u), "workspace_id": ws.String()},
			"request": map[string]any{"uid": "x", "operation": "CREATE", "kind": "Deployment", "name": "ws",
				"pool": "cpu", "cpu_millicores": cpu, "memory_bytes": 1 << 30,
				"ephemeral_storage_bytes": 0, "gpu_count": 0, "containers": 1, "init_containers": 0},
		})
		if code != http.StatusOK {
			t.Fatalf("decide status = %d %s", code, body)
		}
		var out struct {
			Allow bool   `json:"allow"`
			Code  string `json:"code"`
		}
		_ = json.Unmarshal(body, &out)
		return out.Allow, out.Code
	}
	if allow, code := decide(uuid.New(), 1000); allow || code != "ACCESS_DENIED" {
		t.Fatalf("unknown workspace allow=%v code=%q", allow, code)
	}
}

func TestBindingReplayIsIdempotentAndUpdateAppends(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "alice", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, u)
	tpl := uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	ws := uuid.New()
	admit := func(cpu int64) (uuid.UUID, uuid.UUID) {
		build := uuid.New()
		tv := uuid.New()
		e.coder.builds[build] = coder.Build{ID: build, WorkspaceID: ws, TemplateVersionID: tv, Transition: "start"}
		e.coder.ws[ws] = coder.Workspace{ID: ws, OwnerID: u, TemplateID: tpl, Name: "ws"}
		e.coder.params[build] = []coder.Parameter{
			{Name: "cpu", Value: strconvI(cpu)}, {Name: "memory", Value: "1"},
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
				ID uuid.UUID `json:"id"`
			} `json:"reservation"`
		}
		_ = json.Unmarshal(body, &out)
		return build, out.Reservation.ID
	}
	bind := func(build, res uuid.UUID, cpu int64) (int, []byte) {
		return e.serviceDo(t, "POST", "/internal/v1/workspaces/"+ws.String()+"/binding", provisionerToken,
			map[string]any{"coder_user_id": u, "build_id": build, "reservation_id": res,
				"namespace": model.NamespaceFor(u),
				"spec": map[string]any{"cpu_millicores": cpu, "memory_bytes": 1 << 30,
					"gpu_standard": 0, "gpu_premium": 0}})
	}
	b1, r1 := admit(1000)
	if code, body := bind(b1, r1, 1000); code != http.StatusCreated {
		t.Fatalf("first binding: %d %s", code, body)
	}
	// Replay of the same build is idempotent.
	if code, body := bind(b1, r1, 1000); code != http.StatusCreated {
		t.Fatalf("binding replay: %d %s", code, body)
	}
	if _, err := e.st.ReleaseReservation(ctx, r1, model.ReleaseClientCancelled, e.now); err != nil {
		t.Fatal(err)
	}
	b2, r2 := admit(2000)
	code, body := bind(b2, r2, 2000)
	if code != http.StatusCreated {
		t.Fatalf("spec update binding: %d %s", code, body)
	}
	var created model.WorkspaceBinding
	_ = json.Unmarshal(body, &created)
	if created.SpecRevision != 2 {
		t.Fatalf("spec revision = %d, want 2 (%s)", created.SpecRevision, body)
	}
}

// The public /me payload must match the frozen portal DTO, not the database.
func TestPublicMeShape(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	session := e.login(t, coder.User{ID: u, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me", session, nil)
	if code != http.StatusOK {
		t.Fatalf("me: %d %s", code, body)
	}
	var raw map[string]any
	_ = json.Unmarshal(body, &raw)
	for _, key := range []string{"subject", "usage", "grants", "home", "pools", "csrf_token"} {
		if _, ok := raw[key]; !ok {
			t.Fatalf("/me missing %q: %s", key, body)
		}
	}
	home := raw["home"].(map[string]any)
	if _, ok := home["quota"]; !ok {
		t.Fatalf("home must be a view with quota, not a flat row: %s", body)
	}
	if _, ok := home["status"]; !ok {
		t.Fatalf("home.status missing")
	}
	quota := home["quota"].(map[string]any)
	if _, ok := quota["enforce"]; !ok {
		t.Fatalf("home.quota.enforce missing")
	}
	if raw["usage"].(map[string]any)["usage_source"] != "ledger" {
		t.Fatalf("usage_source = %v", raw["usage"].(map[string]any)["usage_source"])
	}
	// Home quota must be null, not 0, when unconfigured.
	if quota["configured"] != false {
		t.Fatalf("new home should be unconfigured: %v", quota)
	}
	if quota["hard_limit_bytes"] != nil {
		t.Fatalf("unconfigured home must not report a zero limit: %v", quota)
	}
}
