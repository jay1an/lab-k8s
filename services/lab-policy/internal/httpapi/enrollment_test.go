package httpapi_test

import (
	"context"
	"strings"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

func TestStudentEnrollmentHTTP(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	admin, owner := uuid.New(), uuid.New()
	at := e.login(t, coder.User{ID: admin, Username: "manager", Status: "active"})
	ut := e.login(t, coder.User{ID: owner, Username: "learner", Status: "active"})
	for _, tok := range []string{at, ut} {
		if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me", tok, nil); code != 200 {
			t.Fatalf("login: %d %s", code, body)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "manager"); err != nil {
		t.Fatal(err)
	}
	base := "/api/v2/lab/platform/admin/users/" + owner.String()
	assert := func(method, route, tok string, payload any, want int, contains string) {
		t.Helper()
		code, raw := e.userDo(t, method, base+route, tok, payload)
		if code != want || !strings.Contains(string(raw), contains) {
			t.Fatalf("%s %s got %d %s", method, route, code, raw)
		}
		if strings.Contains(string(raw), `"linux_username"`) || strings.Contains(string(raw), `"uid"`) {
			t.Fatal("internal identity leaked")
		}
	}
	const route = "/onboarding"
	ok := map[string]any{"username": "learner", "profile": "research"}
	assert("GET", route, at, nil, 200, "disabled")
	assert("POST", route, at, ok, 409, "disabled")
	e.srv.StudentEnrollment = true
	assert("GET", route, ut, nil, 403, "not_admin")
	assert("POST", route, ut, ok, 403, "not_admin")
	assert("GET", route, at, nil, 200, `"home_gib":50`)
	assert("POST", route, at, map[string]any{"username": "learner", "profile": "research", "uid": 212121}, 400, "VALIDATION_FAILED")
	assert("POST", route, at, map[string]any{"username": "learner", "profile": "gpu"}, 400, "VALIDATION_FAILED")
	assert("POST", route, at, map[string]any{"username": "renamed", "profile": "research"}, 409, "account_changed")
	assert("POST", "/home", at, map[string]any{"profile": "starter"}, 400, "VALIDATION_FAILED")
	assert("POST", "/home", at, map[string]any{}, 409, "onboarding_required")
	assert("POST", route, at, ok, 202, `"stage":"namespace"`)
	assert("POST", route, at, ok, 202, `"profile":"research"`)
	assert("GET", route, at, nil, 200, `"profile":"research"`)
	if c, b := e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil); c != 200 || strings.Count(string(b), `"managed_student":true`) != 1 {
		t.Fatalf("desired state not scoped (%d)", c)
	}
	if err := e.st.RevokeAdmin(ctx, admin, admin); err != nil {
		t.Fatal(err)
	}
	assert("POST", route, at, ok, 403, "not_admin")
}
