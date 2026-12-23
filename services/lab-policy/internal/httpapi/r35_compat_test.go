package httpapi_test

import (
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR35OldResourcesSnapshotWithoutLabelsReadable(t *testing.T) {
	raw := snapshotJSON
	raw = strings.Replace(raw, `"labels":{"lab.example/role":"compute","lab.example/gpu-model":"Tesla-T4"},`, "", 1)
	e, _ := r5Env(t, staticResources{raw: []byte(raw)}, staticWorkspaces{})
	session := e.login(t, coder.User{ID: uuid.New(), Username: "r35-old", Status: "active"})
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil); code != 200 {
		t.Fatalf("old snapshot without labels: %d %s", code, body)
	}
}

func TestPublicSnapshotOmitsSchedulerLabels(t *testing.T) {
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{})
	session := e.login(t, coder.User{ID: uuid.New(), Username: "r58-viewer", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
	if code != 200 || strings.Contains(string(body), `"labels":`) || strings.Contains(string(body), "lab.example/role") {
		t.Fatal("public resource snapshot must not include scheduler labels", code)
	}
}
