// Package coderaccess adapts the fixed official Coder v2.38.7 API into the
// read-only workspace and connection views frozen for the Lab portal.
//
// It is deliberately small and self-contained: the Lab policy service owns
// authentication, ownership and the public DTOs; this package only talks to the
// Coder API with a backend-only service token and returns the frozen JSON.
//
// Security rules enforced here:
//   - the service token never leaves the backend and never appears in output;
//   - every returned object is re-checked against the verified owner id, because
//     an upstream owner filter is a convenience, not an authorisation;
//   - every URL is built from validated components and a configured public
//     access URL / app wildcard, never from request input;
//   - desktop VS Code and port preview are handed back to the official page
//     instead of inventing a token-bearing deep link.
package coderaccess

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

// Config describes one reader instance. W2 constructs it from deployment
// configuration; nothing here is user-controlled.
type Config struct {
	// APIBaseURL is the internal Coder API endpoint (for example
	// https://coder.lab.internal:18443). It is never returned to a client.
	APIBaseURL *url.URL
	// AccessURL is the public Coder URL users open. It must be https.
	AccessURL *url.URL
	// AppHostname is the wildcard app hostname, for example
	// "*.apps.lab.internal". Subdomain apps are built below it.
	AppHostname string
	// Token is a Coder API token with read access. Required.
	Token string
	// TerminalPath is the official terminal route template. The fixed
	// v2.38.7 UI routes the terminal at "/{owner}/{workspace}/terminal".
	TerminalPath string

	HTTPClient *http.Client
	Now        func() time.Time
	Timeout    time.Duration
}

// Client implements the policy service's WorkspaceAccessReader.
type Client struct {
	apiBase      *url.URL
	accessURL    *url.URL
	appHostname  string
	token        string
	terminalPath string
	http         *http.Client
	now          func() time.Time
}

// New validates the configuration and builds a reader.
func New(cfg Config) (*Client, error) {
	if cfg.APIBaseURL == nil || cfg.AccessURL == nil {
		return nil, fmt.Errorf("coder API and access URLs are required")
	}
	if cfg.Token == "" {
		return nil, fmt.Errorf("a backend service token is required")
	}
	if cfg.APIBaseURL.Scheme != "https" && cfg.APIBaseURL.Host == "" {
		return nil, fmt.Errorf("coder API URL must be absolute")
	}
	if cfg.AccessURL.Scheme != "https" {
		return nil, fmt.Errorf("the public access URL must be https")
	}
	timeout := cfg.Timeout
	if timeout <= 0 {
		timeout = 10 * time.Second
	}
	client := cfg.HTTPClient
	if client == nil {
		client = &http.Client{Timeout: timeout}
	}
	terminal := cfg.TerminalPath
	if terminal == "" {
		terminal = "/{owner}/{workspace}/terminal"
	}
	now := cfg.Now
	if now == nil {
		now = func() time.Time { return time.Now().UTC() }
	}
	return &Client{
		apiBase:      cfg.APIBaseURL,
		accessURL:    cfg.AccessURL,
		appHostname:  strings.TrimSpace(cfg.AppHostname),
		token:        cfg.Token,
		terminalPath: terminal,
		http:         client,
		now:          now,
	}, nil
}

// --- frozen output types -------------------------------------------------

// WorkspaceSummary is one row of GET /workspaces.
type WorkspaceSummary struct {
	ID          string `json:"id"`
	OwnerID     string `json:"owner_id"`
	OwnerName   string `json:"owner_name"`
	Name        string `json:"name"`
	Status      string `json:"status"`
	AgentStatus string `json:"agent_status"`
	CoderURL    string `json:"coder_url"`
	ObservedAt  string `json:"observed_at"`
}

// WorkspaceList is the frozen list envelope.
type WorkspaceList struct {
	Items      []WorkspaceSummary `json:"items"`
	NextCursor *string            `json:"next_cursor"`
}

// Connection is one of the six unique connection kinds.
type Connection struct {
	Kind       string  `json:"kind"`
	Status     string  `json:"status"`
	AccessMode string  `json:"access_mode"`
	Href       *string `json:"href"`
	Command    *string `json:"command"`
	ReasonCode *string `json:"reason_code"`
}

// WorkspaceConnections is the frozen connections envelope.
type WorkspaceConnections struct {
	WorkspaceID     string       `json:"workspace_id"`
	WorkspaceStatus string       `json:"workspace_status"`
	CoderURL        string       `json:"coder_url"`
	ObservedAt      string       `json:"observed_at"`
	Items           []Connection `json:"items"`
}

// --- Coder wire types (only the fields this adapter needs) ----------------

type coderUser struct {
	ID       uuid.UUID `json:"id"`
	Username string    `json:"username"`
}

type coderApp struct {
	Slug         string `json:"slug"`
	DisplayName  string `json:"display_name"`
	Subdomain    bool   `json:"subdomain"`
	External     bool   `json:"external"`
	SharingLevel string `json:"sharing_level"`
	Health       string `json:"health"`
	Hidden       bool   `json:"hidden"`
}

type coderAgent struct {
	ID     uuid.UUID  `json:"id"`
	Name   string     `json:"name"`
	Status string     `json:"status"`
	Apps   []coderApp `json:"apps"`
}

type coderResource struct {
	Agents []coderAgent `json:"agents"`
}

type coderBuild struct {
	ID        uuid.UUID       `json:"id"`
	Status    string          `json:"status"`
	Resources []coderResource `json:"resources"`
}

type coderWorkspace struct {
	ID          uuid.UUID  `json:"id"`
	OwnerID     uuid.UUID  `json:"owner_id"`
	OwnerName   string     `json:"owner_name"`
	Name        string     `json:"name"`
	LatestBuild coderBuild `json:"latest_build"`
}

type coderWorkspacesResponse struct {
	Workspaces []coderWorkspace `json:"workspaces"`
	Count      int              `json:"count"`
}

// --- HTTP ----------------------------------------------------------------

var (
	ownerPattern     = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`)
	workspacePattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`)
	agentPattern     = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`)
	slugPattern      = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,63}$`)
)

func (c *Client) get(ctx context.Context, path string, out any) error {
	u := *c.apiBase
	full := strings.TrimSuffix(u.Path, "/") + path
	if base, query, ok := strings.Cut(full, "?"); ok {
		u.Path, u.RawQuery = base, query
	} else {
		u.Path = full
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u.String(), nil)
	if err != nil {
		return err
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Coder-Session-Token", c.token)
	resp, err := c.http.Do(req)
	if err != nil {
		// The transport error may contain the URL; never echo it upstream.
		return fmt.Errorf("coder api is unavailable")
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return fmt.Errorf("coder api response could not be read")
	}
	switch {
	case resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden:
		// A bad service token is a configuration fault, not "user not logged in".
		return fmt.Errorf("coder service credentials were rejected")
	case resp.StatusCode == http.StatusNotFound:
		return coder.ErrNotFound
	case resp.StatusCode != http.StatusOK:
		return fmt.Errorf("coder api returned status %d", resp.StatusCode)
	}
	if err := json.Unmarshal(body, out); err != nil {
		return fmt.Errorf("coder api returned malformed JSON")
	}
	return nil
}

func (c *Client) user(ctx context.Context, ownerID uuid.UUID) (coderUser, error) {
	user := coderUser{}
	if err := c.get(ctx, "/api/v2/users/"+ownerID.String(), &user); err != nil {
		return user, err
	}
	if user.ID != ownerID {
		return coderUser{}, coder.ErrNotFound
	}
	if !ownerPattern.MatchString(user.Username) {
		return coderUser{}, fmt.Errorf("coder returned an unusable owner name")
	}
	return user, nil
}

// workspace fetches one workspace.
func (c *Client) workspace(ctx context.Context, workspaceID uuid.UUID) (coderWorkspace, error) {
	w := coderWorkspace{}
	if err := c.get(ctx, "/api/v2/workspaces/"+workspaceID.String(), &w); err != nil {
		return w, err
	}
	if w.ID != workspaceID {
		return coderWorkspace{}, coder.ErrNotFound
	}
	return w, nil
}

// --- public methods ------------------------------------------------------

// ListOwn returns the frozen WorkspaceList for one verified owner.
func (c *Client) ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error) {
	if limit <= 0 || limit > 100 {
		limit = 20
	}
	offset, err := decodeCursor(cursor)
	if err != nil {
		return nil, err
	}
	user, err := c.user(ctx, ownerID)
	if err != nil {
		return nil, err
	}

	// The upstream owner filter takes a username. It narrows the page; every
	// row is still re-checked against ownerID below.
	query := url.Values{}
	query.Set("q", fmt.Sprintf("owner:%q", user.Username))
	query.Set("limit", fmt.Sprint(limit))
	query.Set("offset", fmt.Sprint(offset))

	page := coderWorkspacesResponse{}
	if err := c.get(ctx, "/api/v2/workspaces?"+query.Encode(), &page); err != nil {
		return nil, err
	}

	now := c.now().UTC().Format(time.RFC3339)
	list := WorkspaceList{Items: make([]WorkspaceSummary, 0, len(page.Workspaces))}
	for _, w := range page.Workspaces {
		if w.OwnerID != ownerID {
			// Another account leaked into the page: never forward it.
			continue
		}
		if !ownerPattern.MatchString(w.OwnerName) || !workspacePattern.MatchString(w.Name) {
			continue
		}
		list.Items = append(list.Items, WorkspaceSummary{
			ID:          w.ID.String(),
			OwnerID:     w.OwnerID.String(),
			OwnerName:   w.OwnerName,
			Name:        w.Name,
			Status:      workspaceStatus(w.LatestBuild.Status),
			AgentStatus: agentStatus(w.LatestBuild),
			CoderURL:    c.workspaceURL(w.OwnerName, w.Name),
			ObservedAt:  now,
		})
	}
	if next := offset + len(page.Workspaces); next < page.Count && len(page.Workspaces) > 0 {
		cursorValue := encodeCursor(next)
		list.NextCursor = &cursorValue
	}
	return json.Marshal(list)
}

// ConnectionsOwn returns the six frozen connections for one verified owner's
// workspace. Anything that cannot be verified is reported as unavailable rather
// than guessed.
func (c *Client) ConnectionsOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error) {
	w, err := c.workspace(ctx, workspaceID)
	if err != nil {
		return nil, err
	}
	if w.OwnerID != ownerID {
		// Do not reveal that the workspace exists for somebody else.
		return nil, coder.ErrNotFound
	}
	if !ownerPattern.MatchString(w.OwnerName) || !workspacePattern.MatchString(w.Name) {
		return nil, fmt.Errorf("coder returned an unusable workspace name")
	}

	status := workspaceStatus(w.LatestBuild.Status)
	agents := w.LatestBuild.agents()
	out := WorkspaceConnections{
		WorkspaceID:     w.ID.String(),
		WorkspaceStatus: status,
		CoderURL:        c.workspaceURL(w.OwnerName, w.Name),
		ObservedAt:      c.now().UTC().Format(time.RFC3339),
		Items:           make([]Connection, 0, 6),
	}
	for _, kind := range []string{"terminal", "jupyterlab", "vscode_web", "vscode_desktop", "ssh", "ports"} {
		out.Items = append(out.Items, c.connection(kind, w, agents, status))
	}
	return json.Marshal(out)
}

// workspaceURL is the official workspace page.
func (c *Client) workspaceURL(owner, workspace string) string {
	u := *c.accessURL
	u.Path = "/@" + url.PathEscape(owner) + "/" + url.PathEscape(workspace)
	u.RawQuery = ""
	u.Fragment = ""
	return u.String()
}

// terminalURL uses the route from the fixed v2.38.7 UI:
// "/{owner}/{workspace}/terminal".
func (c *Client) terminalURL(owner, workspace string) string {
	path := strings.ReplaceAll(c.terminalPath, "{owner}", url.PathEscape(owner))
	path = strings.ReplaceAll(path, "{workspace}", url.PathEscape(workspace))
	u := *c.accessURL
	u.Path = path
	u.RawQuery = ""
	u.Fragment = ""
	return u.String()
}

// appURL builds a subdomain or path app URL from validated components only.
func (c *Client) appURL(owner, workspace, agent string, app coderApp) (string, bool) {
	if !slugPattern.MatchString(app.Slug) || !agentPattern.MatchString(agent) {
		return "", false
	}
	if app.Subdomain {
		if c.appHostname == "" || !strings.HasPrefix(c.appHostname, "*.") {
			return "", false
		}
		host := strings.TrimPrefix(c.appHostname, "*.")
		return "https://" + app.Slug + "--" + agent + "--" + workspace + "--" + owner + "." + host + "/", true
	}
	u := *c.accessURL
	u.Path = "/@" + url.PathEscape(owner) + "/" + url.PathEscape(workspace) + "." + url.PathEscape(agent) +
		"/apps/" + url.PathEscape(app.Slug) + "/"
	u.RawQuery = ""
	u.Fragment = ""
	return u.String(), true
}
