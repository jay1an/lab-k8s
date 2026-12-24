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
	input["password"] = "new-sample"
	send("", input, 200)
	send("", input, 200)
	if activations.Load() != 1 || resets.Load() != 0 {
		t.Fatal("replay changed an existing password")
	}
	input["request_id"] = uuid.NewString()
	send("", input, 409)
	reset := "/" + request + "/password"
	password := map[string]any{"username": "learner", "password": secret}
	changed.Store(true)
	send(reset, password, 409)
	changed.Store(false)
	send(reset, password, 200)
	if resets.Load() != 1 {
		t.Fatal("password target not protected")
	}
	var count int
	if err := e.st.Pool().QueryRow(context.Background(), `SELECT (SELECT count(*) FROM idempotency_keys)+
        (SELECT count(*) FROM audit_events a WHERE to_jsonb(a)::text LIKE $1)`, "%"+secret+"%").Scan(&count); err != nil || count != 0 {
		t.Fatal("private fields in idempotent or audit storage", err)
	}
}
