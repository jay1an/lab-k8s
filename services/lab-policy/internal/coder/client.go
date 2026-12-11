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
	ID       uuid.UUID `json:"id"`
	Username string    `json:"username"`
	Status   string    `json:"status"`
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

// BuildParameters returns the resolved rich parameters of a build. The policy
// service derives the spec from these, never from the caller's claim.
func (c *Client) BuildParameters(ctx context.Context, buildID uuid.UUID) ([]Parameter, error) {
	var params []Parameter
	if err := c.get(ctx, "/api/v2/workspacebuilds/"+buildID.String()+"/parameters", c.serviceToken, &params); err != nil {
		return nil, err
	}
	return params, nil
}
