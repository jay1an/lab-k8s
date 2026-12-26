package httpapi_test

import (
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestWorkspaceReaderCannotSuggestStop(t *testing.T) {
	owner := uuid.New()
	for _, claim := range []bool{false, true} {
		data := workspaceListJSON(owner)
		if claim {
			data = strings.Replace(data, `"name":"alice-dev"`, `"name":"alice-dev","gpu_release_suggested":true`, 1)
		}
		e, _ := r5Env(t, staticResources{}, staticWorkspaces{list: []byte(data)})
		session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", session, nil)
		if claim && code != 503 || !claim && code != 200 || strings.Contains(string(body), "gpu_release_suggested") {
			t.Fatalf("unverified hint (claimed %t): %d %s", claim, code, body)
		}
	}
}
