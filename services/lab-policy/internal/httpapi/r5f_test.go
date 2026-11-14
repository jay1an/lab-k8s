package httpapi_test

import (
	"context"
	"encoding/json"
	"net/url"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func mustURL(t *testing.T, raw string) *url.URL {
	t.Helper()
	u, err := url.Parse(raw)
	if err != nil {
		t.Fatal(err)
	}
	return u
}

func mutateSnapshot(t *testing.T, mutate func(map[string]any)) []byte {
	t.Helper()
	var v map[string]any
	if err := json.Unmarshal([]byte(snapshotJSON), &v); err != nil {
		t.Fatal(err)
	}
	mutate(v)
	out, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return out
}

func TestRequiredSnapshotFieldsAreEnforced(t *testing.T) {
	cases := map[string]func(map[string]any){
		"generated_at": func(v map[string]any) { delete(v, "generated_at") },
		"capacity":     func(v map[string]any) { delete(v["nodes"].([]any)[0].(map[string]any), "capacity") },
		"allocatable":  func(v map[string]any) { delete(v["nodes"].([]any)[0].(map[string]any), "allocatable") },
		"summary":      func(v map[string]any) { delete(v["summary"].(map[string]any), "node_count") },
		"source":       func(v map[string]any) { delete(v["sources"].(map[string]any), "metrics") },
	}
	for name, mutate := range cases {
		e, _ := r5Env(t, staticResources{raw: mutateSnapshot(t, mutate)}, staticWorkspaces{})
		session := e.login(t, coder.User{ID: uuid.New(), Username: "u", Status: "active"})
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
		if code != 503 {
			t.Fatalf("%s: missing field accepted: %d %s", name, code, body)
		}
	}
}

func TestNegativeAndOverflowAmountsRejected(t *testing.T) {
	for name, mutate := range map[string]func(map[string]any){
		"negative node cpu": func(v map[string]any) {
			v["nodes"].([]any)[0].(map[string]any)["capacity"].(map[string]any)["cpu_millis"] = -1
		},
		"negative summary gpu": func(v map[string]any) {
			v["summary"].(map[string]any)["capacity"].(map[string]any)["gpu_cards"] = -3
		},
		"overflow gpu memory": func(v map[string]any) {
			v["nodes"].([]any)[0].(map[string]any)["gpu_devices"].([]any)[0].(map[string]any)["memory_total_bytes"] = 9007199254740992
		},
	} {
		e, _ := r5Env(t, staticResources{raw: mutateSnapshot(t, mutate)}, staticWorkspaces{})
		session := e.login(t, coder.User{ID: uuid.New(), Username: "u", Status: "active"})
		code, body := e.userDo(t, "GET", "/api/v2/lab/platform/resources/snapshot", session, nil)
		if code != 503 {
			t.Fatalf("%s accepted: %d %s", name, code, body)
		}
	}
}

func connectionsWith(t *testing.T, owner, ws uuid.UUID, href string, status, mode, reason string) []byte {
	t.Helper()
	items := []map[string]any{}
	for i, k := range []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"} {
		item := map[string]any{"kind": k, "status": "handoff", "access_mode": "coder_handoff",
			"href":    "https://coder.lab.internal/workspaces/alice/ws",
			"command": nil, "reason_code": "official_handoff_required"}
		if i == 0 {
			item["status"] = status
			item["access_mode"] = mode
			if reason == "" {
				item["reason_code"] = nil
			} else {
				item["reason_code"] = reason
			}
			if href != "" {
				item["href"] = href
			} else {
				item["href"] = nil
			}
		}
		items = append(items, item)
	}
	out, _ := json.Marshal(map[string]any{
		"workspace_id": ws, "workspace_status": "running",
		"coder_url":   "https://coder.lab.internal/workspaces/alice/ws",
		"observed_at": "2026-11-14T11:59:00Z", "items": items,
	})
	return out
}

func TestSiblingAppDomainAcceptedAndPortRejected(t *testing.T) {
	owner, ws := uuid.New(), uuid.New()
	app := connectionsWith(t, owner, ws, "https://jupyterlab--ws--alice.apps.lab.internal/", "ready", "direct", "")
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{conns: app})
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", session, nil)
	if code != 200 {
		t.Fatalf("documented app subdomain rejected: %d %s", code, body)
	}

	badPort := connectionsWith(t, owner, ws, "https://coder.lab.internal:9443/@alice/ws", "ready", "direct", "")
	e2, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{conns: badPort})
	s2 := e2.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body = e2.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", s2, nil)
	if code != 503 {
		t.Fatalf("unconfigured port accepted: %d %s", code, body)
	}

	foreign := connectionsWith(t, owner, ws, "https://evil.example/x", "ready", "direct", "")
	e3, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{conns: foreign})
	s3 := e3.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	code, body = e3.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", s3, nil)
	if code != 503 {
		t.Fatalf("foreign host accepted: %d %s", code, body)
	}
}

func TestConnectionContradictionsAreRejected(t *testing.T) {
	owner, ws := uuid.New(), uuid.New()
	// A ready direct connection with no href.
	noHref := connectionsWith(t, owner, ws, "", "ready", "direct", "")
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{conns: noHref})
	session := e.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", session, nil); code != 503 {
		t.Fatalf("direct without href accepted: %d %s", code, body)
	}

	// none with an href.
	bad := connectionsWith(t, owner, ws, "", "unavailable", "none", "workspace_unavailable")
	var parsed map[string]any
	_ = json.Unmarshal(bad, &parsed)
	parsed["items"].([]any)[0].(map[string]any)["href"] = "https://coder.lab.internal/x"
	raw, _ := json.Marshal(parsed)
	e2, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, staticWorkspaces{conns: raw})
	s2 := e2.login(t, coder.User{ID: owner, Username: "alice", Status: "active"})
	if code, body := e2.userDo(t, "GET", "/api/v2/lab/platform/workspaces/"+ws.String()+"/connections", s2, nil); code != 503 {
		t.Fatalf("none with href accepted: %d %s", code, body)
	}
}

func TestCursorErrorsStayValidationErrors(t *testing.T) {
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)},
		staticWorkspaces{list: []byte(`{"items":[],"next_cursor":null}`)})
	session := e.login(t, coder.User{ID: uuid.New(), Username: "u", Status: "active"})
	long := ""
	for i := 0; i < 1100; i++ {
		long += "a"
	}
	code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/workspaces?cursor="+long, session, nil)
	if code != 400 {
		t.Fatalf("bad cursor = %d, want 400", code)
	}
	_ = context.Background()
	_ = model.TierBasic
}
