package httpapi_test

import (
	"net/http"
	"testing"

	"github.com/google/uuid"
)

func TestR41NPilotTokenScope(t *testing.T) {
	e := newEnv(t)
	owner, other := uuid.New(), uuid.New()
	pilotToken := "pilot-expiry-token"
	e.srv.PilotOwners = []uuid.UUID{owner}
	e.srv.Tokens[pilotToken] = "pilot-expiry"

	code, body := e.serviceDo(t, "GET", "/internal/v1/gpu/extra-expirations", pilotToken, nil)
	if code != http.StatusOK {
		t.Fatalf("pilot candidates: %d %s", code, body)
	}
	code, body = e.serviceDo(t, "POST", "/internal/v1/gpu/extra-lease/verify", pilotToken,
		map[string]any{"owner_id": other, "workspace_id": uuid.New(), "grant_id": uuid.New()})
	if code != http.StatusForbidden && code != http.StatusUnauthorized {
		t.Fatalf("outside owner verify: %d %s", code, body)
	}
	code, _ = e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", pilotToken, nil)
	if code != http.StatusForbidden {
		t.Fatalf("pilot role accessed desired-state: %d", code)
	}
	code, body = e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil)
	if code != http.StatusOK {
		t.Fatalf("runtime desired-state regressed: %d %s", code, body)
	}
}
