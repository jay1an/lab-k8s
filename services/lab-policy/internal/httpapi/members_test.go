package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/members"
)

const enrollPath = "/api/v2/lab/platform/admin/members"

type lookup struct{ coder.Verifier }

func (lookup) AccountExists(_ context.Context, name string) (bool, error) {
	return name == "existing", nil
}

func memberAdmin(t *testing.T) (*env, string) {
	t.Helper()
	e := newEnv(t)
	admin := uuid.New()
	if err := e.st.BootstrapAdmin(context.Background(), admin, "manager"); err != nil {
		t.Fatal(err)
	}
	token := e.login(t, coder.User{ID: admin, Username: "manager", Status: "active"})
	e.srv.StudentEnrollment = true
	e.srv.Coder = lookup{e.srv.Coder}
	return e, token
}

func memberDirectory(t *testing.T, base string, student uuid.UUID) *members.Directory {
	dir := t.TempDir()
	for k, v := range map[string]string{"client-secret": strings.Repeat("x", 32), "student": student.String(), "teacher": uuid.NewString()} {
		if err := os.WriteFile(filepath.Join(dir, k), []byte(v), 0600); err != nil {
			t.Fatal(err)
		}
	}
	loaded, err := members.Load(dir, base)
	if err != nil {
		t.Fatal(err)
	}
	return loaded
}

func TestMemberAdminLabelMatchesPlatformRole(t *testing.T) {
	e, token := memberAdmin(t)
	admin := e.coder.sessions[token].ID
	verify := func(name string, want bool) {
		t.Helper()
		const route = "/api/v2/lab/platform/admin/users"
		code, data := e.userDo(t, "GET", route+"?q="+name, token, nil)
		type entry struct {
			Subject struct {
				ID    uuid.UUID `json:"coder_user_id"`
				Admin bool      `json:"is_admin"`
			} `json:"subject"`
		}
		var list struct {
			Items []entry `json:"items"`
		}
		if code != 200 || json.Unmarshal(data, &list) != nil || len(list.Items) != 1 {
			t.Fatalf("list %s: %d", name, code)
		}
		row := list.Items[0].Subject
		code, data = e.userDo(t, "GET", route+"/"+row.ID.String(), token, nil)
		var detail entry
		if code != 200 || json.Unmarshal(data, &detail) != nil || row.Admin != want || detail.Subject.Admin != want {
			t.Fatalf("%s: roster admin=%t, detail admin=%t, want %t", name, row.Admin, detail.Subject.Admin, want)
		}
	}
	// The legacy flag is independent of actual Lab administrator status.
	if _, err := e.st.EnsureSubject(context.Background(), uuid.New(), "retired", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), "UPDATE subjects SET is_admin=(coder_user_id<>$1)", admin); err != nil {
		t.Fatal(err)
	}
	verify("manager", true)
	verify("retired", false)

	const base = "/api/v2/lab/platform"
	request := map[string]any{"pool": "gpu-standard", "gpu_tier": "standard", "gpu_count": 1,
		"duration_seconds": 3600, "reason": "verify role display"}
	if code, _ := e.userDo(t, "POST", base+"/requests", token, request); code != 201 && code != 200 {
		t.Fatalf("fixture request: %d", code)
	}
	code, data := e.userDo(t, "GET", base+"/admin/requests", token, nil)
	var requests struct {
		Items []struct {
			Subject struct {
				Admin bool `json:"is_admin"`
			} `json:"subject"`
		} `json:"items"`
	}
	if code != 200 || json.Unmarshal(data, &requests) != nil || len(requests.Items) != 1 || !requests.Items[0].Subject.Admin {
		t.Fatalf("incorrect applicant label: HTTP %d", code)
	}
}

func TestMemberWriteBoundaries(t *testing.T) {
	e, admin := memberAdmin(t)
	ordinary := e.login(t, coder.User{ID: uuid.New(), Username: "regular", Status: "active"})
	for _, method := range []string{"GET", "POST"} {
		if status, _ := e.userDo(t, method, enrollPath, ordinary, nil); status != 403 {
			t.Fatal(status)
		}
	}
	if status, _ := e.userDo(t, "POST", enrollPath, admin, nil); status != 409 {
		t.Fatal(status)
	}
	e.srv.Members = memberDirectory(t, "http://127.0.0.1:1", uuid.New())
	for _, field := range []string{"email", "extra", "password", "username", "role", "profile", "display_name", "request_id"} {
		body := map[string]any{"username": "student-18", "password": "sample", "profile": "starter", "role": "student", "request_id": uuid.NewString()}
		body[field] = " "
		if field == "role" {
			body[field] = "teacher"
		}
		if field == "display_name" {
			body[field] = "<bad>"
		}
		if status, _ := e.userDo(t, "POST", enrollPath, admin, body); status != 400 {
			t.Errorf("%s got %d", field, status)
		}
	}
	req, _ := http.NewRequest("POST", e.public.URL+enrollPath, strings.NewReader("{}"))
	req.AddCookie(&http.Cookie{Name: "coder_session_token", Value: admin})
	req.Header.Set("Origin", "https://lab.example")
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	if res.StatusCode != 403 {
		t.Fatal("missing CSRF accepted")
	}
	if rows, err := e.st.Registrations(context.Background()); err != nil || len(rows) != 0 {
		t.Fatal("unexpected account request")
	}
}

func TestMemberResumeAfterAmbiguousActivation(t *testing.T) {
	for _, profile := range []string{"research", "custom"} {
		t.Run(profile, func(t *testing.T) { resumeAfterActivation(t, profile) })
	}
}

func resumeAfterActivation(t *testing.T, profile string) {
	e, admin := memberAdmin(t)
	id, group := uuid.New(), uuid.New()
	const realm = "/admin/realms/lab-candidate/users"
	const secret = "not-stored-test-value"
	var created, active, changed atomic.Bool
	var activations, resets atomic.Int32
	var addr atomic.Value
	directory := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/realms/lab-candidate/protocol/openid-connect/token" {
			fmt.Fprint(w, `{"access_token":"fixture-only"}`)
			return
		}
		if r.Header.Get("Authorization") != "Bearer fixture-only" {
			t.Error("missing directory authorization")
			w.WriteHeader(401)
			return
		}
		path := strings.TrimPrefix(r.URL.Path, realm)
		switch {
		case r.Method == "GET" && path == "":
			if r.URL.Query().Get("exact") != "true" {
				t.Error("inexact lookup")
			}
			if created.Load() {
				fmt.Fprintf(w, `[{"id":%q,"username":"learner"}]`, id.String())
			} else {
				fmt.Fprint(w, "[]")
			}
		case r.Method == "POST" && path == "":
			var body map[string]any
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body["enabled"] != false || body["credentials"] != nil {
				t.Error("bad staging")
			}
			if created.Swap(true) {
				t.Error("duplicate identity")
			}
			addr.Store(body["email"])
			w.WriteHeader(201)
		case r.Method == "GET" && path == "/"+id.String():
			json.NewEncoder(w).Encode(map[string]any{"id": id, "username": "learner", "enabled": active.Load(), "email": addr.Load(), "emailVerified": true, "requiredActions": []string{"UPDATE_PASSWORD"}})
		case r.Method == "GET" && path == "/"+id.String()+"/groups":
			if changed.Load() {
				fmt.Fprintf(w, `[{"id":%q,"path":"/lab-teachers"}]`, group.String())
				return
			}
			fmt.Fprintf(w, `[{"id":%q,"path":"/lab-students"}]`, group.String())
		case r.Method == "PUT" && path == "/"+id.String():
			activations.Add(1)
			active.Store(true)
			// Keycloak committed before a lost reply. Never echo the upstream body.
			http.Error(w, secret, 503)
		case r.Method == "PUT" && path == "/"+id.String()+"/reset-password":
			resets.Add(1)
			w.WriteHeader(204)
		default:
			t.Error("unexpected directory operation")
			w.WriteHeader(404)
		}
	}))
	defer directory.Close()
	e.srv.Members = memberDirectory(t, directory.URL, group)
	request := uuid.NewString()
	input := map[string]any{"request_id": request, "username": "existing", "role": "student", "password": secret, "profile": "research"}
	if code, _ := e.userDo(t, "POST", enrollPath, admin, input); code != 409 {
		t.Fatal("Coder collision")
	}
	input["username"] = "learner"
	template := uuid.NewString()
	if profile == "custom" {
		input["profile"] = profile
		input["template"] = map[string]any{"id": template, "revision": 1}
		input["services"] = map[string]any{"gpus": 0, "exchange": false, "projects": false, "advisors": []string{}}
		if code, body := e.userDo(t, "POST", enrollPath, admin, input); code != 409 || !bytes.Contains(body, []byte("template_changed")) || created.Load() {
			t.Fatalf("stale template touched directory or wrong response %d", code)
		}
		putTemplate(t, e, admin, template, 0, 2010)
	}
	send := func(route string, data any, want int) {
		t.Helper()
		raw, _ := json.Marshal(data)
		req, _ := http.NewRequest("POST", e.public.URL+enrollPath+route, bytes.NewReader(raw))
		req.Header.Set("Coder-Session-Token", admin)
		req.Header.Set("Idempotency-Key", request)
		response, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		payload, _ := io.ReadAll(response.Body)
		if response.StatusCode != want || response.Header.Get("Cache-Control") != "no-store" {
			t.Fatalf("got %d want %d", response.StatusCode, want)
		}
		for _, private := range []string{secret, "@users.coder.invalid", id.String(), "fixture-only"} {
			if bytes.Contains(payload, []byte(private)) {
				t.Fatal("private field in response")
			}
		}
	}
	send("", input, 503)
	if profile == "custom" {
		putTemplate(t, e, admin, template, 1, 2011)
		archiveTemplate(t, e, admin, template, 2)
	}

	// The identity is already enabled, but activation was not confirmed
	// locally. Visiting the portal must not create a stray roster entry
	// which hides the administrator's only way to resume this request.
	student := coder.User{ID: uuid.New(), Username: "learner", LoginType: "oidc", Email: addr.Load().(string), Status: "active"}
	session := e.login(t, student)
	const me = "/api/v2/lab/platform/me"
	if code, body := e.userDo(t, "GET", me, session, nil); code != 409 || !bytes.Contains(body, []byte("member_pending")) {
		t.Fatalf("unconfirmed login: %d", code)
	}
	checkPending := func() {
		t.Helper()
		var n int
		if err := e.st.Pool().QueryRow(context.Background(), "SELECT count(*) FROM subjects WHERE username='learner'").Scan(&n); err != nil || n != 0 {
			t.Fatalf("unlinked subject in roster: %d, %v", n, err)
		}
	}
	checkPending()
	input["password"] = "new-sample"
	send("", input, 200)
	send("", input, 200)
	if activations.Load() != 1 || resets.Load() != 0 {
		t.Fatal("replay changed an existing password")
	}
	input["request_id"] = uuid.NewString()
	send("", input, 409)
	// A background read before /me does not consume the registration,
	// open a disk, or prevent a pending account from being reset.
	if code, _ := e.userDo(t, "GET", me+"/storage-access", session, nil); code != 409 {
		t.Fatalf("unlinked background read: %d", code)
	}
	checkPending()
	reset := "/" + request + "/password"
	password := map[string]any{"username": "learner", "password": secret}
	changed.Store(true)
	send(reset, password, 409)
	// Don't use a stale student registration to request a disk after the
	// directory moved the member to a different group before first entry.
	if code, body := e.userDo(t, "GET", me, session, nil); code != 409 || !bytes.Contains(body, []byte("member_changed")) {
		var tasks int
		if err := e.st.Pool().QueryRow(context.Background(), "SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1", student.ID).Scan(&tasks); err != nil {
			t.Fatal(err)
		}
		t.Fatalf("changed role at first entry: HTTP %d, storage tasks %d", code, tasks)
	}
	checkPending()
	changed.Store(false)
	send(reset, password, 200)
	if resets.Load() != 1 {
		t.Fatal("password target not protected")
	}
	for _, route := range []string{me, me + "/storage-access"} {
		if code, _ := e.userDo(t, "GET", route, session, nil); code != 200 {
			t.Fatalf("login after recovery: %s: %d", route, code)
		}
	}
	if profile == "custom" {
		account, err := e.st.AccountDetails(t.Context(), student.ID)
		if err != nil || account.MonthlyCredits != 2010 || *account.Account.Limits.CPUMillicores != 6000 {
			t.Fatal("first login did not use accepted revision", err)
		}
	}
	// A later successful visit uses the already committed link, even if
	// the registration service is paused for maintenance.
	e.srv.Members = nil
	if code, _ := e.userDo(t, "GET", me, session, nil); code != 200 {
		t.Fatalf("existing session depended on the registration service: %d", code)
	}
	var count int
	if err := e.st.Pool().QueryRow(context.Background(), `SELECT (SELECT count(*) FROM idempotency_keys)+
        (SELECT count(*) FROM audit_events a WHERE to_jsonb(a)::text LIKE $1)`, "%"+secret+"%").Scan(&count); err != nil || count != 0 {
		t.Fatal("private fields in idempotent or audit storage", err)
	}
}
