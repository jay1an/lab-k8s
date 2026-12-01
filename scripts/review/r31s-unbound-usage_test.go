package httpapi_test

import (
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestCoordinatorR31SUnboundUsageIsNotFound(t *testing.T) {
	e := newEnv(t)
	session := e.login(t, coder.User{ID: uuid.New(), Username: "r31-unbound", Status: "active"})
	status, _ := e.userDo(t, http.MethodGet,
		"/api/v2/lab/platform/workspaces/"+uuid.NewString()+"/usage", session, nil)
	if status != http.StatusNotFound {
		t.Fatalf("unknown or not-yet-bound workspace usage = HTTP %d, want 404", status)
	}
}
