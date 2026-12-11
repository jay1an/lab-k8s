// Package coderaccess adapts the fixed official Coder v2.38.7 API into the
// read-only workspace and connection views frozen for the Lab portal.
//
// It is deliberately small and self-contained: the Lab policy service owns
// authentication, ownership and the public DTOs; this package only talks to the
// Coder API with a backend-only service token and returns the frozen JSON.
//
// Security invariants enforced here:
//   - the service token is only ever written into a request header, never into
//     output, errors or a redirected request;
//   - redirects are refused, including when the caller injects its own client,
//     and the caller's client is copied rather than mutated;
//   - every returned object is re-checked against the verified owner id, because
//     an upstream owner filter is a convenience, not an authorisation;
//   - every URL is built from validated components, the configured public
//     access origin and the official subdomain name, never from request input;
//   - desktop VS Code and port preview are handed back to the official page
//     instead of inventing a token-bearing deep link.
package coderaccess

import (
	"context"
	"encoding/json"
	"errors"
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

// ErrInvalidRequest marks caller errors (bad limit, forged cursor) so the
// public handler can answer 400 instead of 503.
var ErrInvalidRequest = errors.New("invalid request")

// ErrUpstream marks a dependency failure (malformed body, redirect, status).
var ErrUpstream = errors.New("coder upstream failure")

// maxBodyBytes bounds one upstream response. Larger bodies are treated as a
// dependency failure rather than truncated silently.
const maxBodyBytes = 8 << 20

// Config describes one reader instance. W2 constructs it from deployment
// configuration; nothing here is user-controlled.
type Config struct {
	// APIBaseURL is the internal Coder API endpoint (for example
	// https://coder.lab.internal:18443). It is never returned to a client.
	APIBaseURL *url.URL
	// AccessURL is the public Coder origin users open. It must be https and an
	// origin only (no path, query or fragment).
	AccessURL *url.URL
	// AppHostname is the wildcard app hostname, for example
	// "*.apps.lab.internal". Subdomain apps are built below it.
	AppHostname string
	// Token is a Coder API token with read access. Required.
	Token string
	// TerminalPath is the official terminal route template. The fixed
	// v2.38.7 helper getTerminalHref produces
	// "/@{owner}/{workspace}.{agent}/terminal", so that is the default.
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

var (
	wildcardHostPattern = regexp.MustCompile(`^\*\.[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$`)
	subdomainPattern    = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]*[a-z0-9])?$`)
)

// New validates the configuration and builds a reader.
func New(cfg Config) (*Client, error) {
	if err := validateConfig(cfg); err != nil {
		return nil, err
	}
	timeout := cfg.Timeout
	if timeout <= 0 {
		timeout = 10 * time.Second
	}
	terminal := cfg.TerminalPath
	if terminal == "" {
		terminal = "/@{owner}/{workspace}.{agent}/terminal"
	}
	now := cfg.Now
	if now == nil {
		now = func() time.Time { return time.Now().UTC() }
	}
	access := *cfg.AccessURL
	access.Path = ""
	access.RawQuery = ""
	access.Fragment = ""
	api := *cfg.APIBaseURL
	api.RawQuery = ""
	api.Fragment = ""
	return &Client{
		apiBase:      &api,
		accessURL:    &access,
		appHostname:  strings.TrimSpace(cfg.AppHostname),
		token:        cfg.Token,
		terminalPath: terminal,
		http:         buildHTTPClient(cfg.HTTPClient, timeout),
		now:          now,
	}, nil
}

// validateConfig rejects anything that could turn into an ambiguous target.
func validateConfig(cfg Config) error {
	if cfg.APIBaseURL == nil {
		return fmt.Errorf("coder API URL is required")
	}
	api := cfg.APIBaseURL
	if api.Scheme != "https" && api.Scheme != "http" {
		return fmt.Errorf("coder API URL must be absolute http(s)")
	}
	if api.Host == "" || api.Hostname() == "" {
		return fmt.Errorf("coder API URL must include a host")
	}
	if api.User != nil {
		return fmt.Errorf("coder API URL must not embed credentials")
	}
	if api.RawQuery != "" || api.Fragment != "" {
		return fmt.Errorf("coder API URL must not carry a query or fragment")
	}
	if cfg.AccessURL == nil {
		return fmt.Errorf("public access URL is required")
	}
	access := cfg.AccessURL
	if access.Scheme != "https" {
		return fmt.Errorf("the public access URL must be https")
	}
	if access.Host == "" || access.Hostname() == "" {
		return fmt.Errorf("the public access URL must include a host")
	}
	if access.User != nil {
		return fmt.Errorf("the public access URL must not embed credentials")
	}
	if access.RawQuery != "" || access.Fragment != "" {
		return fmt.Errorf("the public access URL must be an origin without query or fragment")
	}
	if p := strings.TrimSuffix(access.Path, "/"); p != "" {
		return fmt.Errorf("the public access URL must be an origin without a path")
	}
	if cfg.AppHostname != "" && !wildcardHostPattern.MatchString(cfg.AppHostname) {
		return fmt.Errorf("the app hostname must be a wildcard DNS name such as *.apps.example")
	}
	if cfg.Token == "" {
		return fmt.Errorf("a backend service token is required")
	}
	if cfg.TerminalPath != "" {
		path := cfg.TerminalPath
		if !strings.HasPrefix(path, "/") || strings.HasPrefix(path, "//") || strings.Contains(path, "://") {
			return fmt.Errorf("the terminal path must be rooted and must not name a host")
		}
		if !strings.Contains(path, "{owner}") || !strings.Contains(path, "{workspace}") {
			return fmt.Errorf("the terminal path must reference {owner} and {workspace}")
		}
		if len(path) > 256 {
			return fmt.Errorf("the terminal path is too long")
		}
	}
	return nil
}

// errRedirect is returned instead of following a redirect: following one would
// replay the service token to whatever host the response names.
var errRedirect = errors.New("coder API redirected")

// buildHTTPClient returns a client that never follows redirects. An injected
// client is copied, not mutated, so the caller's shared client keeps its own
// policy.
func buildHTTPClient(injected *http.Client, timeout time.Duration) *http.Client {
	if injected == nil {
		return &http.Client{
			Timeout:       timeout,
			CheckRedirect: refuseRedirect,
		}
	}
	clone := *injected
	if clone.Timeout <= 0 {
		clone.Timeout = timeout
	}
	clone.CheckRedirect = refuseRedirect
	return &clone
}

func refuseRedirect(*http.Request, []*http.Request) error { return errRedirect }

// --- frozen output types -------------------------------------------------

// WorkspaceSummary is one row of GET /workspaces.
type WorkspaceSummary struct {
	ID                string     `json:"id"`
	OwnerID           string     `json:"owner_id"`
	OwnerName         string     `json:"owner_name"`
	Name              string     `json:"name"`
	Status            string     `json:"status"`
	AgentStatus       string     `json:"agent_status"`
	CoderURL          string     `json:"coder_url"`
	ObservedAt        string     `json:"observed_at"`
	TemplateVersionID *uuid.UUID `json:"template_version_id,omitempty"`
	BuildID           *uuid.UUID `json:"build_id,omitempty"`
	TemplateOutdated  *bool      `json:"template_outdated,omitempty"`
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
	Slug          string `json:"slug"`
	DisplayName   string `json:"display_name"`
	Subdomain     bool   `json:"subdomain"`
	SubdomainName string `json:"subdomain_name"`
	External      bool   `json:"external"`
	Command       string `json:"command"`
	SharingLevel  string `json:"sharing_level"`
	Health        string `json:"health"`
	Hidden        bool   `json:"hidden"`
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
	ID                uuid.UUID `json:"id"`
	BuildNumber       int       `json:"build_number"`
	Transition        string    `json:"transition"`
	TemplateVersionID uuid.UUID `json:"template_version_id"`
	Status            string    `json:"status"`
	Job               struct {
		Status string `json:"status"`
	} `json:"job"`
	Resources []coderResource `json:"resources"`
}

type coderWorkspace struct {
	ID          uuid.UUID  `json:"id"`
	Outdated    *bool      `json:"outdated"`
	OwnerID     uuid.UUID  `json:"owner_id"`
	OwnerName   string     `json:"owner_name"`
	Name        string     `json:"name"`
	LatestBuild coderBuild `json:"latest_build"`
}

type coderWorkspacesResponse struct {
	// Pointers distinguish a legitimate empty list from a missing field: a
	// response without "workspaces" is malformed, not empty.
	Workspaces *[]coderWorkspace `json:"workspaces"`
	Count      *int              `json:"count"`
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
		return fmt.Errorf("%w: request could not be built", ErrUpstream)
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Coder-Session-Token", c.token)
	resp, err := c.http.Do(req)
	if err != nil {
		// Never echo the transport error: it can contain the internal URL.
		if errors.Is(err, errRedirect) {
			return fmt.Errorf("%w: the coder API redirected", ErrUpstream)
		}
		return fmt.Errorf("%w: the coder API is unavailable", ErrUpstream)
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(io.LimitReader(resp.Body, maxBodyBytes+1))
	if err != nil {
		return fmt.Errorf("%w: the response could not be read", ErrUpstream)
	}
	if len(body) > maxBodyBytes {
		return fmt.Errorf("%w: the response exceeded the size limit", ErrUpstream)
	}

	switch {
	case resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden:
		return fmt.Errorf("%w: coder service credentials were rejected", ErrUpstream)
	case resp.StatusCode == http.StatusNotFound:
		return coder.ErrNotFound
	case resp.StatusCode >= 300 && resp.StatusCode < 400:
		return fmt.Errorf("%w: the coder API redirected", ErrUpstream)
	case resp.StatusCode != http.StatusOK:
		return fmt.Errorf("%w: the coder API returned status %d", ErrUpstream, resp.StatusCode)
	}
	if err := json.Unmarshal(body, out); err != nil {
		return fmt.Errorf("%w: the coder API returned malformed JSON", ErrUpstream)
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
		return coderUser{}, fmt.Errorf("%w: unusable owner name", ErrUpstream)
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
	if err := validateWorkspaceShape(w); err != nil {
		return coderWorkspace{}, err
	}
	return w, nil
}

// validateWorkspaceShape rejects partial objects instead of filling defaults.
func validateWorkspaceShape(w coderWorkspace) error {
	if w.OwnerID == uuid.Nil || w.Name == "" || w.LatestBuild.Status == "" {
		return fmt.Errorf("%w: the workspace object is incomplete", ErrUpstream)
	}
	return nil
}

// --- public methods ------------------------------------------------------

// ListOwn returns the frozen WorkspaceList for one verified owner.
func (c *Client) ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error) {
	if ownerID == uuid.Nil {
		return nil, fmt.Errorf("%w: owner id is required", ErrInvalidRequest)
	}
	if limit < 1 || limit > 100 {
		return nil, fmt.Errorf("%w: limit must be between 1 and 100", ErrInvalidRequest)
	}
	offset, err := decodeCursor(cursor)
	if err != nil {
		return nil, err
	}
	user, err := c.user(ctx, ownerID)
	if err != nil {
		return nil, err
	}

	query := url.Values{}
	query.Set("q", fmt.Sprintf("owner:%q", user.Username))
	query.Set("limit", fmt.Sprint(limit))
	query.Set("offset", fmt.Sprint(offset))

	page := coderWorkspacesResponse{}
	if err := c.get(ctx, "/api/v2/workspaces?"+query.Encode(), &page); err != nil {
		return nil, err
	}
	if page.Workspaces == nil || page.Count == nil {
		return nil, fmt.Errorf("%w: the workspace list response is missing required fields", ErrUpstream)
	}
	if *page.Count < 0 || *page.Count < len(*page.Workspaces) {
		return nil, fmt.Errorf("%w: the workspace list count is inconsistent", ErrUpstream)
	}

	now := c.now().UTC().Format(time.RFC3339)
	list := WorkspaceList{Items: make([]WorkspaceSummary, 0, len(*page.Workspaces))}
	for _, w := range *page.Workspaces {
		if err := validateWorkspaceShape(w); err != nil {
			return nil, err
		}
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
	if next := offset + len(*page.Workspaces); next < *page.Count && len(*page.Workspaces) > 0 {
		cursorValue := encodeCursor(next)
		list.NextCursor = &cursorValue
	}
	return json.Marshal(list)
}

// ConnectionsOwn returns the six frozen connections for one verified owner's
// workspace. Anything that cannot be verified is reported as unavailable rather
// than guessed.
func (c *Client) ConnectionsOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error) {
	if ownerID == uuid.Nil || workspaceID == uuid.Nil {
		return nil, fmt.Errorf("%w: workspace and owner are required", ErrInvalidRequest)
	}
	w, err := c.workspace(ctx, workspaceID)
	if err != nil {
		return nil, err
	}
	if w.OwnerID != ownerID {
		// Do not reveal that the workspace exists for somebody else.
		return nil, coder.ErrNotFound
	}
	if !ownerPattern.MatchString(w.OwnerName) || !workspacePattern.MatchString(w.Name) {
		return nil, fmt.Errorf("%w: unusable workspace name", ErrUpstream)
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

// terminalURL follows the fixed v2.38.7 helper getTerminalHref:
// "/@{owner}/{workspace}.{agent}/terminal".
func (c *Client) terminalURL(owner, workspace, agent string) string {
	path := strings.ReplaceAll(c.terminalPath, "{owner}", url.PathEscape(owner))
	path = strings.ReplaceAll(path, "{workspace}", url.PathEscape(workspace))
	path = strings.ReplaceAll(path, "{agent}", url.PathEscape(agent))
	u := *c.accessURL
	u.Path = path
	u.RawQuery = ""
	u.Fragment = ""
	return u.String()
}

// appURL uses the official subdomain name when the API provides one, and only
// falls back to the canonical (agent-less for non-port apps) form otherwise.
func (c *Client) appURL(owner, workspace, agent string, app coderApp) (string, bool) {
	if app.Subdomain {
		if c.appHostname == "" {
			return "", false
		}
		host := strings.TrimPrefix(c.appHostname, "*.")
		label := strings.TrimSpace(app.SubdomainName)
		if label == "" {
			// db2sdk.AppSubdomain drops the agent for non-port apps.
			label = app.Slug + "--" + workspace + "--" + owner
		}
		if strings.ContainsAny(label, "/:@ ") || !subdomainPattern.MatchString(strings.ReplaceAll(label, "--", "-")) {
			return "", false
		}
		return "https://" + label + "." + host + "/", true
	}
	if !slugPattern.MatchString(app.Slug) || !agentPattern.MatchString(agent) {
		return "", false
	}
	u := *c.accessURL
	u.Path = "/@" + url.PathEscape(owner) + "/" + url.PathEscape(workspace) + "." + url.PathEscape(agent) +
		"/apps/" + url.PathEscape(app.Slug) + "/"
	u.RawQuery = ""
	u.Fragment = ""
	return u.String(), true
}
