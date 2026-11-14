package httpapi_test

import (
	"context"
	"encoding/json"
	"fmt"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/coderaccess"
)

func TestNumericNullAndMissingRejected(t *testing.T) {
	cases := map[string]func(map[string]any){
		"null capacity cpu": func(v map[string]any) {
			v["summary"].(map[string]any)["capacity"].(map[string]any)["cpu_millis"] = nil
		},
		"empty allocated": func(v map[string]any) {
			v["summary"].(map[string]any)["allocated"] = map[string]any{}
		},
		"null gpu count": func(v map[string]any) {
			v["summary"].(map[string]any)["allocated"].(map[string]any)["gpu_cards"] = nil
		},
		"null node memory": func(v map[string]any) {
			v["nodes"].([]any)[0].(map[string]any)["capacity"].(map[string]any)["memory_bytes"] = nil
		},
		"string node cpu": func(v map[string]any) {
			v["nodes"].([]any)[0].(map[string]any)["capacity"].(map[string]any)["cpu_millis"] = "1"
		},
		"null gpu index": func(v map[string]any) {
			v["nodes"].([]any)[0].(map[string]any)["gpu_devices"].([]any)[0].(map[string]any)["index"] = nil
		},
	}
	for name, mutate := range cases {
		e, _ := r5Env(t, staticResources{raw: mutateSnapshot(t, mutate)}, staticWorkspaces{})
		session := e.login(t, coder.User{ID: uuid.New(), Username: "u", Status: "active"})
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
		if code != 503 {
			t.Fatalf("%s accepted: %d %s", name, code, body)
		}
	}
}

func TestInvalidCursorMapsToBadRequest(t *testing.T) {
	bad := errorWorkspaces{err: fmt.Errorf("%w: cursor is malformed", coderaccess.ErrInvalidRequest)}
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, bad)
	session := e.login(t, coder.User{ID: uuid.New(), Username: "u", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces?cursor=bad", session, nil)
	if code != 400 {
		t.Fatalf("invalid cursor = %d, want 400: %s", code, body)
	}
}

type errorWorkspaces struct{ err error }

func (e errorWorkspaces) ListOwn(context.Context, uuid.UUID, int, string) (json.RawMessage, error) {
	return nil, e.err
}
func (e errorWorkspaces) ConnectionsOwn(context.Context, uuid.UUID, uuid.UUID) (json.RawMessage, error) {
	return nil, e.err
}

func TestOtherUpstreamErrorsStay503(t *testing.T) {
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, errorWorkspaces{err: fmt.Errorf("boom")})
	session := e.login(t, coder.User{ID: uuid.New(), Username: "u", Status: "active"})
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces", session, nil); code != 503 {
		t.Fatalf("generic upstream error = %d: %s", code, body)
	}
}
