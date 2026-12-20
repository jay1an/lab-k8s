package expiry

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestCoderClientUsesOfficialStopAndWriteToken(t *testing.T) {
	var gotAuth, gotPath, gotTransition string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth = r.Header.Get("Coder-Session-Token")
		gotPath = r.URL.Path
		if r.Method == http.MethodGet {
			_ = json.NewEncoder(w).Encode(map[string]any{"latest_build": map[string]any{"id": "build-1", "workspace_id": "ws", "transition": "start", "status": "running"}})
			return
		}
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		gotTransition, _ = body["transition"].(string)
		_ = json.NewEncoder(w).Encode(map[string]any{"id": "stop-build-1"})
	}))
	defer srv.Close()
	c := NewCoderClient(srv.URL, "write-token")
	b, err := c.LatestBuild(t.Context(), "ws")
	if err != nil || b.ID != "build-1" {
		t.Fatalf("latest %+v %v", b, err)
	}
	id, err := c.Stop(t.Context(), "ws", "build-1")
	if err != nil || id != "stop-build-1" {
		t.Fatalf("stop %q %v", id, err)
	}
	if gotAuth != "write-token" || gotPath != "/api/v2/workspaces/ws/builds" || gotTransition != "stop" {
		t.Fatalf("auth=%q path=%q transition=%q", gotAuth, gotPath, gotTransition)
	}
}

func TestCandidateSourceRequiresVersionAndDecodes(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"before": "2026-12-08T00:00:00Z",
			"items": []any{map[string]any{"owner_id": "o", "workspace_id": "ws", "namespace": "ns", "build_id": "b", "reservation_id": "r", "grant_id": "g", "spec_revision": 1, "expires_at": "2026-12-08T01:00:00Z"}}})
	}))
	defer srv.Close()
	src := NewHTTPCandidateSource(srv.URL, "runtime-token")
	snap, err := src.Candidates(t.Context())
	if err != nil || snap.Version != 0 || len(snap.Candidates) != 1 {
		t.Fatalf("snap %+v %v", snap, err)
	}
}

func TestCoderWriteTokenScopeRejectsSecondWorkspace(t *testing.T) {
	var allowedStops int
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/api/v2/workspaces/allowed/builds" && r.Method == http.MethodPost {
			allowedStops++
			_ = json.NewEncoder(w).Encode(map[string]any{"id": "stop-allowed"})
			return
		}
		if r.URL.Path == "/api/v2/workspaces/other/builds" {
			http.Error(w, "forbidden by test Coder policy", http.StatusForbidden)
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()
	c := NewCoderClient(srv.URL, "write-token")
	if _, err := c.Stop(t.Context(), "allowed", "b"); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Stop(t.Context(), "other", "b"); err == nil {
		t.Fatal("second workspace was not denied")
	}
	if allowedStops != 1 {
		t.Fatalf("allowed stops=%d", allowedStops)
	}
}

func TestCoderClientWorkspaceOwnerAndSuspendUser(t *testing.T) {
	var suspendPath, suspendToken string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/v2/workspaces/ws":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"id": "ws", "owner_id": "owner-1",
				"latest_build": map[string]any{"id": "build-1", "workspace_id": "ws", "status": "running"},
			})
		case "/api/v2/users/owner-1/status/suspend":
			suspendPath, suspendToken = r.URL.Path, r.Header.Get("Coder-Session-Token")
			_ = json.NewEncoder(w).Encode(map[string]any{"status": "suspended"})
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()
	c := NewCoderClient(srv.URL, "dedicated-offboard-token")
	ws, err := c.Workspace(t.Context(), "ws")
	if err != nil || ws.ID != "ws" || ws.OwnerID != "owner-1" || ws.LatestBuild == nil || ws.LatestBuild.ID != "build-1" {
		t.Fatalf("workspace=%+v err=%v", ws, err)
	}
	status, err := c.SuspendUser(t.Context(), "owner-1")
	if err != nil || status != "suspended" || suspendPath != "/api/v2/users/owner-1/status/suspend" || suspendToken != "dedicated-offboard-token" {
		t.Fatalf("status=%q path=%q token=%q err=%v", status, suspendPath, suspendToken, err)
	}
}
