package coderaccess

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync/atomic"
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
	workspaces []map[string]any
	workspace  map[string]any
	count      int
	status     int
	delay      time.Duration
	lastQuery  string
	// rawList overrides the list body when set.
	rawList string
	// extra lets a test answer a specific path.
	extra http.HandlerFunc
}

func (f *fakeCoder) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if f.delay > 0 {
			time.Sleep(f.delay)
		}
		if f.extra != nil {
			f.extra(w, r)
			return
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
			if f.rawList != "" {
				_, _ = w.Write([]byte(f.rawList))
				return
			}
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

func testConfig(apiBase *url.URL) Config {
	access, _ := url.Parse("https://coder.example.invalid")
	return Config{
		APIBaseURL:  apiBase,
		AccessURL:   access,
		AppHostname: "*.apps.example.invalid",
		Token:       token,
		Timeout:     2 * time.Second,
		Now:         func() time.Time { return time.Date(2026, 11, 14, 12, 0, 0, 0, time.UTC) },
	}
}

func newTestClient(t *testing.T, fake *fakeCoder) (*Client, *httptest.Server) {
	t.Helper()
	server := fake.server(t)
	apiBase, _ := url.Parse(server.URL)
	client, err := New(testConfig(apiBase))
	if err != nil {
		t.Fatalf("new client: %v", err)
	}
	return client, server
}

func connections(t *testing.T, client *Client) WorkspaceConnections {
	t.Helper()
	raw, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID))
	if err != nil {
		t.Fatalf("connections: %v", err)
	}
	out := WorkspaceConnections{}
	if err := json.Unmarshal(raw, &out); err != nil {
		t.Fatal(err)
	}
	return out
}

func TestListOwnFiltersByOwnerAndPaginates(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", count: 3,
		workspaces: []map[string]any{
			workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{agentJSON("main", "connected")}),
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
	if list.Items[0].CoderURL != "https://coder.example.invalid/@alice/ws-a" {
		t.Fatalf("coder_url = %s", list.Items[0].CoderURL)
	}
	if list.NextCursor == nil {
		t.Fatal("expected a next cursor")
	}
	if !strings.Contains(fake.lastQuery, "owner") {
		t.Fatalf("owner filter was not applied: %s", fake.lastQuery)
	}
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 2, "not-a-cursor"); !errors.Is(err, ErrInvalidRequest) {
		t.Fatalf("a forged cursor must be an input error, got %v", err)
	}
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 0, ""); !errors.Is(err, ErrInvalidRequest) {
		t.Fatal("an out-of-range limit must be an input error")
	}
}

func TestConnectionsForRunningOwnerWorkspace(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected",
				appJSON("jupyterlab", true, "healthy", "owner"),
				appJSON("code-server", false, "healthy", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()

	out := connections(t, client)
	if len(out.Items) != 6 {
		t.Fatalf("expected six connections, got %d", len(out.Items))
	}
	kinds := map[string]Connection{}
	for _, item := range out.Items {
		kinds[item.Kind] = item
	}

	// Fixed v2.38.7 getTerminalHref: "/@{owner}/{workspace}.{agent}/terminal".
	if got := kinds["terminal"]; got.Status != "ready" || got.Href == nil ||
		*got.Href != "https://coder.example.invalid/@alice/ws-a.main/terminal" {
		t.Fatalf("terminal = %+v", got)
	}
	// db2sdk.AppSubdomain drops the agent for non-port apps; without a
	// subdomain_name from the API the canonical form is slug--workspace--owner.
	if got := kinds["jupyterlab"]; got.Status != "ready" || got.Href == nil ||
		*got.Href != "https://jupyterlab--ws-a--alice.apps.example.invalid/" {
		t.Fatalf("jupyterlab = %+v", got)
	}
	if got := kinds["vscode_web"]; got.Status != "ready" || got.Href == nil ||
		*got.Href != "https://coder.example.invalid/@alice/ws-a.main/apps/code-server/" {
		t.Fatalf("vscode_web = %+v", got)
	}
	if got := kinds["vscode_desktop"]; got.Status != "handoff" || got.AccessMode != "coder_handoff" {
		t.Fatalf("vscode_desktop = %+v", got)
	}
	if got := kinds["ssh"]; got.Status != "ready" || got.Command == nil || *got.Command != "coder ssh ws-a" {
		t.Fatalf("ssh = %+v", got)
	}
	if got := kinds["ports"]; got.Status != "handoff" {
		t.Fatalf("ports = %+v", got)
	}

	raw, _ := json.Marshal(out)
	if strings.Contains(string(raw), token) || strings.Contains(string(raw), "127.0.0.1") {
		t.Fatalf("connections leaked a credential or the internal address: %s", raw)
	}
}

// Coordinator R5 regression: a redirect must not carry the service token.
func TestRedirectDoesNotForwardServiceCredential(t *testing.T) {
	var leaked atomic.Bool
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		leaked.Store(r.Header.Get("Coder-Session-Token") != "")
		_, _ = w.Write([]byte(`{}`))
	}))
	defer target.Close()
	origin := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusFound)
	}))
	defer origin.Close()

	api, _ := url.Parse(origin.URL)
	client, err := New(testConfig(api))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); !errors.Is(err, ErrUpstream) {
		t.Fatalf("a redirect must be a dependency error, got %v", err)
	}
	if leaked.Load() {
		t.Fatal("Coder-Session-Token was forwarded to the redirect destination")
	}
}

// The same must hold when the caller injects a shared client, and the caller's
// client must not be mutated.
func TestRedirectIsRefusedForInjectedClient(t *testing.T) {
	var leaked atomic.Bool
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		leaked.Store(r.Header.Get("Coder-Session-Token") != "")
		_, _ = w.Write([]byte(`{}`))
	}))
	defer target.Close()
	origin := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusFound)
	}))
	defer origin.Close()

	shared := &http.Client{Timeout: 2 * time.Second}
	api, _ := url.Parse(origin.URL)
	cfg := testConfig(api)
	cfg.HTTPClient = shared
	client, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); !errors.Is(err, ErrUpstream) {
		t.Fatalf("redirect must be refused, got %v", err)
	}
	if leaked.Load() {
		t.Fatal("the injected client forwarded the token across a redirect")
	}
	if shared.CheckRedirect != nil {
		t.Fatal("the caller's shared client was mutated")
	}
}

// Coordinator R5 regression: health=disabled means "no health check", not
// "app missing".
func TestDisabledHealthcheckIsNotMissingApp(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected", appJSON("jupyterlab", true, "disabled", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()
	out := connections(t, client)
	for _, item := range out.Items {
		if item.Kind != "jupyterlab" {
			continue
		}
		if item.Status == "not_configured" {
			t.Fatalf("health=disabled was reported as a missing app: %+v", item)
		}
		if item.Status != "ready" || item.Href == nil {
			t.Fatalf("an installed app without a health check should be directly usable: %+v", item)
		}
	}
}

// Coordinator R5 regression: missing/unknown health must not be ready.
func TestUnknownHealthIsNotReady(t *testing.T) {
	fake := &fakeCoder{
		owner: "alice", count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected", appJSON("jupyterlab", true, "", "owner")),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()
	out := connections(t, client)
	for _, item := range out.Items {
		if item.Kind != "jupyterlab" {
			continue
		}
		if item.Status == "ready" || item.Href != nil {
			t.Fatalf("unknown health was marked ready: %+v", item)
		}
		if item.ReasonCode == nil || *item.ReasonCode != "capability_unknown" {
			t.Fatalf("reason = %v", item.ReasonCode)
		}
	}
}

// Coordinator R5 regression: the official subdomain_name is authoritative.
func TestUseOfficialSubdomainName(t *testing.T) {
	app := appJSON("jupyterlab", true, "healthy", "owner")
	app["subdomain_name"] = "jupyterlab--ws-a--alice"
	fake := &fakeCoder{
		owner: "alice", count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected", app),
		}),
	}
	client, server := newTestClient(t, fake)
	defer server.Close()
	out := connections(t, client)
	for _, item := range out.Items {
		if item.Kind != "jupyterlab" {
			continue
		}
		if item.Href == nil || *item.Href != "https://jupyterlab--ws-a--alice.apps.example.invalid/" {
			t.Fatalf("did not use the canonical subdomain_name: %+v", item)
		}
	}
}

// Coordinator R5 regression: a malformed upstream list is a failure, not an
// empty success.
func TestMalformedListIsNotEmptySuccess(t *testing.T) {
	fake := &fakeCoder{owner: "alice", rawList: `{}`}
	client, server := newTestClient(t, fake)
	defer server.Close()
	if raw, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); err == nil {
		t.Fatalf("malformed list reported as success: %s", raw)
	} else if !errors.Is(err, ErrUpstream) {
		t.Fatalf("want a dependency error, got %v", err)
	}
}

func TestIncompleteListObjectsAreRejected(t *testing.T) {
	fake := &fakeCoder{owner: "alice", rawList: `{"workspaces":[{"id":"22222222-2222-4222-8222-222222222222"}],"count":1}`}
	client, server := newTestClient(t, fake)
	defer server.Close()
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); !errors.Is(err, ErrUpstream) {
		t.Fatalf("an incomplete workspace object must fail closed, got %v", err)
	}
}

func TestInconsistentCountIsRejected(t *testing.T) {
	fake := &fakeCoder{owner: "alice", rawList: `{"workspaces":[],"count":-1}`}
	client, server := newTestClient(t, fake)
	defer server.Close()
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); !errors.Is(err, ErrUpstream) {
		t.Fatalf("a negative count must fail, got %v", err)
	}
}

func TestLegalEmptyListIsAllowed(t *testing.T) {
	fake := &fakeCoder{owner: "alice", rawList: `{"workspaces":[],"count":0}`}
	client, server := newTestClient(t, fake)
	defer server.Close()
	raw, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, "")
	if err != nil {
		t.Fatalf("an empty result is legal: %v", err)
	}
	list := WorkspaceList{}
	if err := json.Unmarshal(raw, &list); err != nil || len(list.Items) != 0 {
		t.Fatalf("list = %s", raw)
	}
}

func TestOversizedResponseIsRefused(t *testing.T) {
	big := strings.Repeat("a", maxBodyBytes+10)
	fake := &fakeCoder{owner: "alice", rawList: `{"workspaces":[],"count":0,"padding":"` + big + `"}`}
	client, server := newTestClient(t, fake)
	defer server.Close()
	if _, err := client.ListOwn(context.Background(), uuid.MustParse(ownerID), 20, ""); !errors.Is(err, ErrUpstream) {
		t.Fatalf("an oversized response must fail, got %v", err)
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
			fake := &fakeCoder{owner: "alice", count: 1, workspace: workspaceJSON(wsID, ownerID, "ws-a", tc.build, tc.agents)}
			client, server := newTestClient(t, fake)
			defer server.Close()
			out := connections(t, client)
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
		{"hidden", func() map[string]any {
			a := appJSON("jupyterlab", true, "healthy", "owner")
			a["hidden"] = true
			return a
		}(), "not_configured", "app_not_configured"},
		{"unhealthy", appJSON("jupyterlab", true, "unhealthy", "owner"), "unavailable", "app_unhealthy"},
		{"initializing", appJSON("jupyterlab", true, "initializing", "owner"), "starting", "app_starting"},
		{"public share", appJSON("jupyterlab", true, "healthy", "public"), "unavailable", "safe_target_unavailable"},
		{"external", func() map[string]any {
			a := appJSON("jupyterlab", true, "healthy", "owner")
			a["external"] = true
			return a
		}(), "unavailable", "safe_target_unavailable"},
		{"command app", func() map[string]any {
			a := appJSON("jupyterlab", true, "healthy", "owner")
			a["command"] = "npx"
			return a
		}(), "unavailable", "safe_target_unavailable"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			apps := []map[string]any{}
			if tc.app != nil {
				apps = append(apps, tc.app)
			}
			fake := &fakeCoder{owner: "alice", count: 1,
				workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{agentJSON("main", "connected", apps...)})}
			client, server := newTestClient(t, fake)
			defer server.Close()
			out := connections(t, client)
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
	fake := &fakeCoder{owner: "alice", count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected"), agentJSON("gpu", "connected"),
		})}
	client, server := newTestClient(t, fake)
	defer server.Close()
	out := connections(t, client)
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
	fake := &fakeCoder{owner: "alice", count: 1, workspace: workspaceJSON(wsID, otherID, "ws-a", "running", nil)}
	client, server := newTestClient(t, fake)
	defer server.Close()
	if _, err := client.ConnectionsOwn(context.Background(), uuid.MustParse(ownerID), uuid.MustParse(wsID)); !errors.Is(err, coder.ErrNotFound) {
		t.Fatalf("cross-owner access must look like not-found, got %v", err)
	}
}

func TestMaliciousNamesCannotEscapeTheConfiguredHosts(t *testing.T) {
	fake := &fakeCoder{owner: "alice", count: 1,
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("../../evil", "connected",
				appJSON("jupyterlab", true, "healthy", "owner"),
				appJSON("code-server", false, "healthy", "owner")),
		})}
	client, server := newTestClient(t, fake)
	defer server.Close()
	out := connections(t, client)
	for _, item := range out.Items {
		switch item.Kind {
		case "terminal", "jupyterlab", "vscode_web":
			if item.Href != nil {
				t.Fatalf("%s built a link from a hostile agent name: %s", item.Kind, *item.Href)
			}
			if item.ReasonCode == nil || *item.ReasonCode != "safe_target_unavailable" {
				t.Fatalf("%s reason = %v", item.Kind, item.ReasonCode)
			}
		}
	}
}

func TestTimeoutIsAnErrorNotAnEmptyList(t *testing.T) {
	fake := &fakeCoder{owner: "alice", delay: 200 * time.Millisecond}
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
	if !errors.Is(err, ErrUpstream) || strings.Contains(err.Error(), token) {
		t.Fatalf("err = %v", err)
	}
}

func TestConfigValidation(t *testing.T) {
	okAPI, _ := url.Parse("https://coder.internal:18443")
	okAccess, _ := url.Parse("https://coder.lab.internal")
	cases := map[string]func(*Config){
		"http access":        func(c *Config) { c.AccessURL, _ = url.Parse("http://coder.lab.internal") },
		"access with path":   func(c *Config) { c.AccessURL, _ = url.Parse("https://coder.lab.internal/portal") },
		"access with query":  func(c *Config) { c.AccessURL, _ = url.Parse("https://coder.lab.internal/?x=1") },
		"access userinfo":    func(c *Config) { c.AccessURL, _ = url.Parse("https://user:pw@coder.lab.internal") },
		"api with query":     func(c *Config) { c.APIBaseURL, _ = url.Parse("https://coder.internal/?a=1") },
		"api userinfo":       func(c *Config) { c.APIBaseURL, _ = url.Parse("https://user:pw@coder.internal") },
		"api relative":       func(c *Config) { c.APIBaseURL, _ = url.Parse("coder.internal") },
		"bad wildcard":       func(c *Config) { c.AppHostname = "apps.example.invalid" },
		"wildcard with path": func(c *Config) { c.AppHostname = "*.apps/evil" },
		"terminal no owner":  func(c *Config) { c.TerminalPath = "/{workspace}/terminal" },
		"terminal absolute":  func(c *Config) { c.TerminalPath = "https://evil/{owner}/{workspace}" },
		"empty token":        func(c *Config) { c.Token = "" },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			cfg := Config{APIBaseURL: okAPI, AccessURL: okAccess, AppHostname: "*.apps.example", Token: token}
			mutate(&cfg)
			if _, err := New(cfg); err == nil {
				t.Fatal("configuration should have been rejected")
			}
		})
	}
	if _, err := New(Config{APIBaseURL: okAPI, AccessURL: okAccess, AppHostname: "*.apps.example", Token: token}); err != nil {
		t.Fatalf("a valid configuration must be accepted: %v", err)
	}
}

func TestOutputMatchesFrozenSchema(t *testing.T) {
	fake := &fakeCoder{owner: "alice", count: 1,
		workspaces: []map[string]any{workspaceJSON(wsID, ownerID, "ws-a", "running", nil)},
		workspace: workspaceJSON(wsID, ownerID, "ws-a", "running", []map[string]any{
			agentJSON("main", "connected", appJSON("jupyterlab", true, "healthy", "owner"), appJSON("code-server", false, "healthy", "owner")),
		})}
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
	statuses := map[string]bool{"ready": true, "starting": true, "stopped": true, "not_configured": true, "unavailable": true, "handoff": true}
	modes := map[string]bool{"direct": true, "coder_handoff": true, "instruction": true, "none": true}
	kinds := map[string]bool{}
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
		if href, ok := item["href"]; ok && href != nil && !strings.HasPrefix(href.(string), "https://") {
			t.Fatalf("href is not https: %v", href)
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
