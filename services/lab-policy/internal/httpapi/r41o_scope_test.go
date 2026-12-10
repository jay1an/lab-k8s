package httpapi_test

import (
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR41NPilotRequiresOwner(t *testing.T) {
	e := newEnv(t)
	token := "pilot-expiry-empty"
	e.srv.Tokens[token] = "pilot-expiry"
	e.srv.PilotOwners = nil
	if code, body := e.serviceDo(t, "GET", "/internal/v1/gpu/extra-expirations", token, nil); code != http.StatusForbidden {
		t.Fatalf("candidate empty scope: %d %s", code, body)
	}
	if code, body := e.serviceDo(t, "POST", "/internal/v1/gpu/extra-lease/verify", token,
		map[string]any{"owner_id": uuid.New(), "workspace_id": uuid.New(), "grant_id": uuid.New()}); code != http.StatusForbidden {
		t.Fatalf("verify empty scope: %d %s", code, body)
	}
	// Shared runtime remains usable.
	e.login(t, coder.User{ID: uuid.New(), Username: "noop", Status: "active"})
	if code, body := e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil); code != http.StatusOK {
		t.Fatalf("runtime: %d %s", code, body)
	}
}
