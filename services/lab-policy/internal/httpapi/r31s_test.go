package httpapi_test

import (
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR31SUnboundWorkspaceUsageIsNotFound(t *testing.T) {
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{})
	owner := uuid.New()
	tok := e.login(t, coder.User{ID: owner, Username: "r31s", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+uuid.NewString()+"/usage", "", nil); code != 401 {
		t.Fatalf("anonymous = %d", code)
	}
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+uuid.NewString()+"/usage", tok, nil); code != 404 {
		t.Fatalf("unbound = %d %s", code, body)
	}
}
