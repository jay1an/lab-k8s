package coderaccess

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

const (
	ownerID = "11111111-1111-4111-8111-111111111111"
	otherID = "99999999-9999-4999-8999-999999999999"
	wsID    = "22222222-2222-4222-8222-222222222222"
	otherWS = "33333333-3333-4333-8333-333333333333"
	token   = "coder-service-token-do-not-leak"
)

type fakeCoder struct {
	owner      string
	ownerID    string
	workspaces []map[string]any
	workspace  map[string]any
	count      int
	status     int
	delay      time.Duration
	lastQuery  string
}

func (f *fakeCoder) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if f.delay > 0 {
			time.Sleep(f.delay)
		}
		if r.Header.Get("Coder-Session-Token") != token {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		if f.status != 0 {
			w.WriteHeader(f.status)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		switch {
		case strings.HasPrefix(r.URL.Path, "/api/v2/users/"):
			id := strings.TrimPrefix(r.URL.Path, "/api/v2/users/")
			_ = json.NewEncoder(w).Encode(map[string]any{"id": id, "username": f.owner})
		case r.URL.Path == "/api/v2/workspaces":
			f.lastQuery = r.URL.RawQuery
			_ = json.NewEncoder(w).Encode(map[string]any{"workspaces": f.workspaces, "count": f.count})
		case strings.HasPrefix(r.URL.Path, "/api/v2/workspaces/"):
			_ = json.NewEncoder(w).Encode(f.workspace)
		default:
			http.NotFound(w, r)
		}
	}))
}

func workspaceJSON(id, owner, name, build string, agents []map[string]any) map[string]any {
	resources := []any{}
	if agents != nil {
		resources = append(resources, map[string]any{"agents": agents})
	}
	return map[string]any{
		"id": id, "owner_id": owner, "owner_name": "alice", "name": name,
		"latest_build": map[string]any{"id": uuid.NewString(), "status": build, "resources": resources},
	}
}

func agentJSON(name, status string, apps ...map[string]any) map[string]any {
	if apps == nil {
		apps = []map[string]any{}
	}
	return map[string]any{"id": uuid.NewString(), "name": name, "status": status, "apps": apps}
}

func appJSON(slug string, subdomain bool, health, share string) map[string]any {
	return map[string]any{"slug": slug, "subdomain": subdomain, "health": health, "sharing_level": share}
}

func newTestClient(t *testing.T, fake *fakeCoder) (*Client, *httptest.Server) {
	t.Helper()
	server := fake.server(t)
	apiBase, _ := url.Parse(server.URL)
	access, _ := url.Parse("https://coder.example.invalid")
	client, err := New(Config{
		APIBaseURL:  apiBase,
		AccessURL:   access,
		AppHostname: "*.apps.example.invalid",
		Token:       token,
		Timeout:     2 * time.Second,
		Now:         func() time.Time { return time.Date(2026, 11, 14, 12, 0, 0, 0, time.UTC) },
	})
	if err != nil {
		t.Fatalf("new client: %v", err)
	}
	return client, server
}

func TestListOwnFiltersByOwnerAndPaginates(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", ownerID: ownerID, count: 3,
		workspaces: []map[string]any{
			workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{agentJSON("main", "connected")}),
			// Another owner's workspace must never be forwarded.
			workspaceJSON(otherWS, otherID, "ws-other", "running", nil),
		},
	}
	client, server := newTestClient(t, fake)
	defer server.Close()

	raw, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 2, "")
	if err != nil {
		t.Fatalf("list: %v", err)
	}
	list := WorkspaceList{}
	if err := json.Unmarshal(raw, &list); err != nil {
		t.Fatal(err)
	}
	if len(list.Items) != 1 || list.Items[0].ID != wsID {
		t.Fatalf("items = %+v", list.Items)
	}
	if list.Items[0].OwnerID != ownerID || list.Items[0].Status != "running" || list.Items[0].AgentStatus != "connected" {
		t.Fatalf("summary = %+v", list.Items[0])
	}
	if list.Items[0].CoderURL != "https://coder.example.invalid/@alice/ws-a" {
		t.Fatalf("coder_url = %s", list.Items[0].CoderURL)
	}
	if list.NextCursor == nil {
		t.Fatal("expected a next cursor when the upstream has more rows")
	}
	if !strings.Contains(fake.lastQuery, "owner%3A%22alice%22") && !strings.Contains(fake.lastQuery, "owner:\"alice\"") {
		t.Fatalf("owner filter was not applied: %s", fake.lastQuery)
	}

	// A cursor we did not produce is rejected, not treated as offset 0.
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 2, "not-a-cursor"); err == nil {
		t.Fatal("a forged cursor must be rejected")
	}
}

func TestConnectionsForRunningOwnerWorkspace(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", ownerID: ownerID, count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected",
				appJSON("jupyterlab", true, "healthy", "owner"),
				appJSON("code-server", false, "healthy", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()

	raw, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
	if err != nil {
		t.Fatalf("connections: %v", err)
	}
	out := WorkspaceConnections{}
	if err := json.Unmarshal(raw, &out); err != nil {
		t.Fatal(err)
	}
	if len(out.Items) != 6 {
		t.Fatalf("expected six connections, got %d", len(out.Items))
	}
	kinds := map[string]Connection{}
	for _, item := range out.Items {
		kinds[item.Kind] = item
	}
	for _, kind := range []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"} {
		if _, ok := kinds[kind]; !ok {
			t.Fatalf("missing connection kind %s", kind)
		}
	}

	if got := kinds["terminal"]; got.Status != "ready" || got.AccessMode != "direct" || got.Href == nil ||
		*got.Href != "https://coder.example.invalid/alice/ws-a/terminal" {
		t.Fatalf("terminal = %+v", got)
	}
	if got := kinds["jupyterlab"]; got.Status != "ready" || got.Href == nil ||
		*got.Href != "https://jupyterlab--main--ws-a--alice.apps.example.invalid/" {
		t.Fatalf("jupyterlab = %+v", got)
	}
	if got := kinds["vscode_web"]; got.Status != "ready" || got.Href == nil ||
		*got.Href != "https://coder.example.invalid/@alice/ws-a.main/apps/code-server/" {
		t.Fatalf("vscode_web = %+v", got)
	}
	if got := kinds["vscode_desktop"]; got.Status != "handoff" || got.AccessMode != "coder_handoff" ||
		got.ReasonCode == nil || *got.ReasonCode != "official_handoff_required" {
		t.Fatalf("vscode_desktop = %+v", got)
	}
	if got := kinds["ssh"]; got.Status != "ready" || got.AccessMode != "instruction" ||
		got.Command == nil || *got.Command != "coder ssh ws-a" {
		t.Fatalf("ssh = %+v", got)
	}
	if got := kinds["ports"]; got.Status != "handoff" || got.AccessMode != "coder_handoff" {
		t.Fatalf("ports = %+v", got)
	}

	// No secret may appear in the serialised output.
	if strings.Contains(string(raw), token) || strings.Contains(string(raw), "127.0.0.1") {
		t.Fatalf("connections leaked a credential or the internal address: %s", raw)
	}
}

func TestConnectionStates(t *testing.T) {
	cases := []struct {
		name       string
		build      string
		agents     []map[string]any
		wantStatus string
		wantReason string
	}{
		{"stopped", "stopped", nil, "stopped", "workspace_stopped"},
		{"starting", "pending", nil, "starting", "workspace_starting"},
		{"stopping", "stopping", nil, "stopped", "workspace_stopping"},
		{"failed", "failed", nil, "unavailable", "workspace_unavailable"},
		{"agent disconnected", "running", []map[string]any{agentJSON("main", "disconnected")}, "unavailable", "agent_disconnected"},
		{"agent connecting", "running", []map[string]any{agentJSON("main", "connecting")}, "starting", "agent_connecting"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			fake := &fakeCoder{
				owner: "alice", ownerID: ownerID, count: 1,
				workspace: workspaceJSON(wsID, ownerID, "ws-a", tc.build, tc.agents),
			}
			client, server := newTestClient(t, fake)
			defer server.Close()
			raw, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
			if err != nil {
				t.Fatalf("connections: %v", err)
			}
			out := WorkspaceConnections{}
			_ = json.Unmarshal(raw, &out)
			for _, item := range out.Items {
				if item.Status != tc.wantStatus || item.ReasonCode == nil || *item.ReasonCode != tc.wantReason {
					t.Fatalf("%s: %+v want %s/%s", item.Kind, item, tc.wantStatus, tc.wantReason)
				}
				if item.Href != nil || item.Command != nil {
					t.Fatalf("%s must not carry a target in this state", item.Kind)
				}
			}
		})
	}
}

func TestAppHealthAndConfiguration(t *testing.T) {
	cases := []struct {
		name       string
		app        map[string]any
		wantStatus string
		wantReason string
	}{
		{"missing", nil, "not_configured", "app_not_configured"},
		{"unhealthy", appJSON("jupyterlab", true, "unhealthy", "owner"), "unavailable", "app_unhealthy"},
		{"initializing", appJSON("jupyterlab", true, "initializing", "owner"), "starting", "app_starting"},
		{"disabled", appJSON("jupyterlab", true, "disabled", "owner"), "not_configured", "app_not_configured"},
		{"public share", appJSON("jupyterlab", true, "healthy", "public"), "unavailable", "safe_target_unavailable"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			apps := []map[string]any{}
			if tc.app != nil {
				apps = append(apps, tc.app)
			}
			fake := &fakeCoder{
				owner: "alice", ownerID: ownerID, count: 1,
				workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
					agentJSON("main", "connected", apps...),
				}),
			}
			client, server := newTestClient(t, fake)
			defer server.Close()
			raw, _ := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
			out := WorkspaceConnections{}
			_ = json.Unmarshal(raw, &out)
			for _, item := range out.Items {
				if item.Kind != "jupyterlab" {
					continue
				}
				if item.Status != tc.wantStatus || item.ReasonCode == nil || *item.ReasonCode != tc.wantReason {
					t.Fatalf("jupyterlab = %+v, want %s/%s", item, tc.wantStatus, tc.wantReason)
				}
			}
		})
	}
}

func TestMultipleAgentsRequireOfficialSelection(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", ownerID: ownerID, count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected"),
			agentJSON("gpu", "connected"),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()
	raw, _ := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
	out := WorkspaceConnections{}
	_ = json.Unmarshal(raw, &out)
	for _, item := range out.Items {
		if item.Kind == "ssh" {
			if item.Status != "ready" {
				t.Fatalf("ssh should stay usable with several agents: %+v", item)
			}
			continue
		}
		if item.Status != "handoff" || item.ReasonCode == nil || *item.ReasonCode != "agent_selection_required" {
			t.Fatalf("%s = %+v", item.Kind, item)
		}
	}
}

func TestForeignWorkspaceIsNotFound(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", ownerID: otherID, count: 1,
		workspace: workspaceJSON(wsID, otherID, "ws-a", "running", nil),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()

	if _, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID)); !errors.Is(err, coder.ErrNotFound) {
		t.Fatalf("cross-owner access must look like not-found, got %v", err)
	}
}

func TestMaliciousAppCannotEscapeTheConfiguredHosts(t *testing.T) {
	// A hostile agent name cannot be used to build a subdomain URL.
	fake := &fakeCoder{
		owner: "alice", ownerID: ownerID, count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("../../evil", "connected", appJSON("jupyterlab", true, "healthy", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()
	raw, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
	if err != nil {
		t.Fatalf("connections: %v", err)
	}
	out := WorkspaceConnections{}
	_ = json.Unmarshal(raw, &out)
	for _, item := range out.Items {
		if item.Kind != "jupyterlab" {
			continue
		}
		if item.Href != nil {
			t.Fatalf("a malicious slug produced a link: %s", *item.Href)
		}
		if item.ReasonCode == nil || *item.ReasonCode != "safe_target_unavailable" {
			t.Fatalf("reason = %v", *item.ReasonCode)
		}
	}
}

func TestMaliciousSlugIsNotOfferedAtAll(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", ownerID: ownerID, count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected", appJSON("../../evil", true, "healthy", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()
	raw, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
	if err != nil {
		t.Fatalf("connections: %v", err)
	}
	out := WorkspaceConnections{}
	_ = json.Unmarshal(raw, &out)
	for _, item := range out.Items {
		if item.Href == nil {
			continue
		}
		href := *item.Href
		if !strings.HasPrefix(href, "https://coder.example.invalid/") &&
			!strings.HasSuffix(strings.SplitN(href, "/", 4)[2], ".apps.example.invalid") {
			t.Fatalf("%s escaped the configured hosts: %s", item.Kind, href)
		}
		if strings.Contains(href, "evil") {
			t.Fatalf("%s carried the hostile slug: %s", item.Kind, href)
		}
	}
}

func TestTimeoutIsAnErrorNotAnEmptyList(t *testing.T) {
	fake := &fakeCoder{owner: "alice", ownerID: ownerID, delay: 200 * time.Millisecond}
	client, server := newTestClient(t, fake)
	defer server.Close()
	client.http.Timeout = 20 * time.Millisecond
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); err == nil {
		t.Fatal("a timeout must surface as an error")
	}
}

func TestBadCredentialsAreNotReportedAsMissingUser(t *testing.T) {
	fake := &fakeCoder{status: http.StatusUnauthorized}
	client, server := newTestClient(t, fake)
	defer server.Close()
	_, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, "")
	if err == nil || errors.Is(err, coder.ErrNotFound) {
		t.Fatalf("a credential failure must not look like not-found: %v", err)
	}
	if strings.Contains(err.Error(), token) {
		t.Fatal("the error leaked the service token")
	}
}

func TestNewRejectsUnsafeConfiguration(t *testing.T) {
	apiBase, _ := url.Parse("https://coder.internal")
	insecure, _ := url.Parse("http://coder.example")
	if _, err := New(Config{APIBaseURL: apiBase, AccessURL: insecure, Token: token}); err == nil {
		t.Fatal("an http access URL must be rejected")
	}
	if _, err := New(Config{APIBaseURL: apiBase, AccessURL: apiBase, Token: ""}); err == nil {
		t.Fatal("a missing token must be rejected")
	}
}

// TestOutputMatchesFrozenSchema checks the exact key set and enum values of the
// frozen v1.2 contract. A field added or renamed here would break the portal
// generator, so the shape is asserted rather than assumed.
func TestOutputMatchesFrozenSchema(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", ownerID: ownerID, count: 1,
		workspaces: []map[string]any{workspaceJSON(wsID, ownerID, "ws-a", "running", nil)},
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected",
				appJSON("jupyterlab", true, "healthy", "owner"),
				appJSON("code-server", false, "healthy", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()

	raw, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, "")
	if err != nil {
		t.Fatal(err)
	}
	list := map[string]any{}
	if err := json.Unmarshal(raw, &list); err != nil {
		t.Fatal(err)
	}
	assertKeys(t, list, "items", "next_cursor")
	for _, item := range list["items"].([]any) {
		assertKeys(t, item.(map[string]any), "id", "owner_id", "owner_name", "name", "status", "agent_status", "coder_url", "observed_at")
	}

	raw, err = client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
	if err != nil {
		t.Fatal(err)
	}
	conns := map[string]any{}
	if err := json.Unmarshal(raw, &conns); err != nil {
		t.Fatal(err)
	}
	assertKeys(t, conns, "workspace_id", "workspace_status", "coder_url", "observed_at", "items")
	items := conns["items"].([]any)
	if len(items) != 6 {
		t.Fatalf("items = %d, want 6", len(items))
	}
	kinds := map[string]bool{}
	statuses := map[string]bool{"ready": true, "starting": true, "stopped": true, "not_configured": true, "unavailable": true, "handoff": true}
	modes := map[string]bool{"direct": true, "coder_handoff": true, "instruction": true, "none": true}
	for _, entry := range items {
		item := entry.(map[string]any)
		assertKeys(t, item, "kind", "status", "access_mode", "href", "command", "reason_code")
		kind := item["kind"].(string)
		if kinds[kind] {
			t.Fatalf("duplicate kind %s", kind)
		}
		kinds[kind] = true
		if !statuses[item["status"].(string)] || !modes[item["access_mode"].(string)] {
			t.Fatalf("invalid enum in %+v", item)
		}
		if href, ok := item["href"]; ok && href != nil {
			if !strings.HasPrefix(href.(string), "https://") {
				t.Fatalf("href is not https: %v", href)
			}
		}
	}
	for _, kind := range []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"} {
		if !kinds[kind] {
			t.Fatalf("missing kind %s", kind)
		}
	}
}

func assertKeys(t *testing.T, object map[string]any, want ...string) {
	t.Helper()
	if len(object) != len(want) {
		t.Fatalf("keys = %v, want exactly %v", keysOf(object), want)
	}
	for _, key := range want {
		if _, ok := object[key]; !ok {
			t.Fatalf("missing key %q in %v", key, keysOf(object))
		}
	}
}

func keysOf(object map[string]any) []string {
	out := make([]string, 0, len(object))
	for key := range object {
		out = append(out, key)
	}
	return out
}
