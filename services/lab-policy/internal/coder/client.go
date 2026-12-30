// Package coder talks to the official Coder v2 API. It never modifies Coder:
// it validates a user session and reads the workspace, build and parameters
// that already exist.
package coder

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/google/uuid"
)

// ErrUnauthorized means the session token is not valid.
var ErrUnauthorized = errors.New("coder session is not valid")

// ErrNotFound means the object does not exist or is not visible to the caller.
var ErrNotFound = errors.New("coder object not found")

// User is the subset of /api/v2/users/me that the policy service needs.
type User struct {
	ID        uuid.UUID `json:"id"`
	Username  string    `json:"username"`
	Email     string    `json:"email,omitempty"`
	LoginType string    `json:"login_type,omitempty"`
	Status    string    `json:"status"`
}

// Workspace is the subset of /api/v2/workspaces/{id}.
type Workspace struct {
	ID          uuid.UUID `json:"id"`
	OwnerID     uuid.UUID `json:"owner_id"`
	TemplateID  uuid.UUID `json:"template_id"`
	Name        string    `json:"name"`
	Deleted     bool      `json:"deleted"`
	LatestBuild *Build    `json:"latest_build,omitempty"`
}

// Build is the subset of /api/v2/workspacebuilds/{id}.
type Build struct {
	CreatedAt         time.Time `json:"created_at"`
	ID                uuid.UUID `json:"id"`
	BuildNumber       int       `json:"build_number"`
	WorkspaceID       uuid.UUID `json:"workspace_id"`
	WorkspaceOwnerID  uuid.UUID `json:"workspace_owner_id"`
	TemplateVersionID uuid.UUID `json:"template_version_id"`
	Transition        string    `json:"transition"`
	Status            string    `json:"status"`
	Job               Job       `json:"job"`
}

type Job struct {
	Status string `json:"status"`
}

// TemplateVersion is the official Coder template/version binding used by the
// environment catalog. The policy service reads it; it never writes Coder.
type TemplateVersion struct {
	ID         uuid.UUID `json:"id"`
	TemplateID uuid.UUID `json:"template_id"`
}

// Template is the read-only template identity and its trusted active version.
type Template struct {
	ID              uuid.UUID `json:"id"`
	Name            string    `json:"name"`
	ActiveVersionID uuid.UUID `json:"active_version_id"`
}

// RichParameter is the public rich-parameter metadata. Options are values, not
// template variables or credentials.
type RichParameter struct {
	Name         string   `json:"name"`
	DisplayName  string   `json:"display_name"`
	Type         string   `json:"type"`
	DefaultValue string   `json:"default_value"`
	Default      string   `json:"default"`
	Options      []string `json:"options"`
}

// TemplateVariable is returned only to the publish-stage catalog generator. It
// is not exposed by the member API.
type TemplateVariable struct {
	Name      string `json:"name"`
	Value     string `json:"value"`
	Sensitive bool   `json:"sensitive"`
}

// CatalogReader is an optional read-only Coder surface used by the workspace
// image catalog. Keeping it separate preserves the older Verifier fakes.
type CatalogReader interface {
	Template(ctx context.Context, id uuid.UUID) (Template, error)
	TemplateVersionRichParameters(ctx context.Context, id uuid.UUID) ([]RichParameter, error)
}

// Parameter is one resolved rich parameter of a build.
type Parameter struct {
	Name  string `json:"name"`
	Value string `json:"value"`
}

// Verifier is the behaviour the policy engine depends on. Tests use a fake.
type Verifier interface {
	ValidateSession(ctx context.Context, token string) (User, error)
	Workspace(ctx context.Context, id uuid.UUID) (Workspace, error)
	WorkspaceIncludingDeleted(ctx context.Context, id uuid.UUID) (Workspace, error)
	Build(ctx context.Context, id uuid.UUID) (Build, error)
	BuildParameters(ctx context.Context, buildID uuid.UUID) ([]Parameter, error)
	TemplateVersion(ctx context.Context, id uuid.UUID) (TemplateVersion, error)
}

// Client is the HTTP implementation.
type Client struct {
	baseURL      string
	serviceToken string
	http         *http.Client
}

// New builds a client. serviceToken is the Lab service account, used for the
// cross-checks; it is never derived from a user request.
func New(baseURL, serviceToken string) *Client {
	return &Client{
		baseURL:      strings.TrimRight(baseURL, "/"),
		serviceToken: serviceToken,
		http: &http.Client{
			Timeout: 5 * time.Second,
			// A service or user token must never follow a redirect to another
			// host; the fixed API answers directly.
			CheckRedirect: func(*http.Request, []*http.Request) error {
				return http.ErrUseLastResponse
			},
		},
	}
}

var _ Verifier = (*Client)(nil)

func (c *Client) get(ctx context.Context, path, token string, out any) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.baseURL+path, nil)
	if err != nil {
		return err
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Coder-Session-Token", token)
	resp, err := c.http.Do(req)
	if err != nil {
		return fmt.Errorf("coder api %s: %w", path, err)
	}
	defer resp.Body.Close()
	switch {
	case resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden:
		return ErrUnauthorized
	case resp.StatusCode == http.StatusNotFound:
		return ErrNotFound
	case resp.StatusCode != http.StatusOK:
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		return fmt.Errorf("coder api %s: status %d: %s", path, resp.StatusCode, strings.TrimSpace(string(body)))
	}
	return json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(out)
}

// ValidateSession resolves a user session token to the immutable user.
func (c *Client) ValidateSession(ctx context.Context, token string) (User, error) {
	if token == "" {
		return User{}, ErrUnauthorized
	}
	var u User
	if err := c.get(ctx, "/api/v2/users/me", token, &u); err != nil {
		return User{}, err
	}
	if u.ID == uuid.Nil {
		return User{}, ErrUnauthorized
	}
	return u, nil
}

// AccountExists uses the existing read-only principal. This is only a
// preflight. Actual ownership is established by ValidateSession on login.
func (c *Client) AccountExists(ctx context.Context, name string) (bool, error) {
	var u User
	err := c.get(ctx, "/api/v2/users/"+url.PathEscape(name), c.serviceToken, &u)
	if errors.Is(err, ErrNotFound) {
		return false, nil
	}
	if err != nil || u.ID == uuid.Nil {
		return false, errors.New("cannot verify Coder name")
	}
	return true, nil
}

// Workspace reads a workspace with the service account.
func (c *Client) Workspace(ctx context.Context, id uuid.UUID) (Workspace, error) {
	var w Workspace
	if err := c.get(ctx, "/api/v2/workspaces/"+id.String(), c.serviceToken, &w); err != nil {
		return Workspace{}, err
	}
	return w, nil
}

// Build reads a workspace build with the service account.
func (c *Client) WorkspaceIncludingDeleted(ctx context.Context, id uuid.UUID) (Workspace, error) {
	var w Workspace
	if err := c.get(ctx, "/api/v2/workspaces/"+id.String()+"?include_deleted=true", c.serviceToken, &w); err != nil {
		return Workspace{}, err
	}
	return w, nil
}

func (c *Client) Build(ctx context.Context, id uuid.UUID) (Build, error) {
	var b Build
	if err := c.get(ctx, "/api/v2/workspacebuilds/"+id.String(), c.serviceToken, &b); err != nil {
		return Build{}, err
	}
	return b, nil
}

func (c *Client) TemplateVersion(ctx context.Context, id uuid.UUID) (TemplateVersion, error) {
	var tv TemplateVersion
	if err := c.get(ctx, "/api/v2/templateversions/"+id.String(), c.serviceToken, &tv); err != nil {
		return TemplateVersion{}, err
	}
	return tv, nil
}

// Template reads the active version marker from Coder; it is read-only.
func (c *Client) Template(ctx context.Context, id uuid.UUID) (Template, error) {
	var t Template
	if err := c.get(ctx, "/api/v2/templates/"+id.String(), c.serviceToken, &t); err != nil {
		return Template{}, err
	}
	return t, nil
}

// TemplateVersionRichParameters reads public parameter metadata. It never
// reads template variable values.
func (c *Client) TemplateVersionRichParameters(ctx context.Context, id uuid.UUID) ([]RichParameter, error) {
	var raw []struct {
		Name         string          `json:"name"`
		DisplayName  string          `json:"display_name"`
		Type         string          `json:"type"`
		DefaultValue string          `json:"default_value"`
		Default      string          `json:"default"`
		Options      json.RawMessage `json:"options"`
	}
	if err := c.get(ctx, "/api/v2/templateversions/"+id.String()+"/rich-parameters", c.serviceToken, &raw); err != nil {
		return nil, err
	}
	out := make([]RichParameter, 0, len(raw))
	for _, r := range raw {
		p := RichParameter{Name: r.Name, DisplayName: r.DisplayName, Type: r.Type, DefaultValue: r.DefaultValue, Default: r.Default}
		if p.DefaultValue == "" {
			p.DefaultValue = r.Default
		}
		if len(r.Options) > 0 && string(r.Options) != "null" {
			var asStrings []string
			if json.Unmarshal(r.Options, &asStrings) == nil {
				p.Options = asStrings
			} else {
				var objs []struct {
					Name  string `json:"name"`
					Value string `json:"value"`
				}
				if json.Unmarshal(r.Options, &objs) == nil {
					for _, o := range objs {
						if o.Value != "" {
							p.Options = append(p.Options, o.Value)
						} else if o.Name != "" {
							p.Options = append(p.Options, o.Name)
						}
					}
				}
			}
		}
		out = append(out, p)
	}
	return out, nil
}

// TemplateVersionVariables is used only by the publish-stage generator. The
// caller must refuse sensitive entries; the member endpoint never calls it.
func (c *Client) TemplateVersionVariables(ctx context.Context, id uuid.UUID) ([]TemplateVariable, error) {
	var rows []TemplateVariable
	if err := c.get(ctx, "/api/v2/templateversions/"+id.String()+"/variables", c.serviceToken, &rows); err != nil {
		return nil, err
	}
	return rows, nil
}

// BuildParameters returns the resolved rich parameters of a build. The policy
// service derives the spec from these, never from the caller's claim.
func (c *Client) BuildParameters(ctx context.Context, buildID uuid.UUID) ([]Parameter, error) {
	var params []Parameter
	if err := c.get(ctx, "/api/v2/workspacebuilds/"+buildID.String()+"/parameters", c.serviceToken, &params); err != nil {
		return nil, err
	}
	return params, nil
}
