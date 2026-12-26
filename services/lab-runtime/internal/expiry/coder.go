package expiry

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// CoderClient uses the official Coder v2 build API with a dedicated write
// token. Read-only collection elsewhere must continue using its read token.
type CoderClient struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

func NewCoderClient(baseURL, token string) *CoderClient {
	return &CoderClient{BaseURL: strings.TrimSuffix(baseURL, "/"), Token: token,
		HTTP: &http.Client{Timeout: 20 * time.Second,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
}

func (c *CoderClient) do(ctx context.Context, method, path string, body any, out any) error {
	var r io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return err
		}
		r = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.BaseURL+path, r)
	if err != nil {
		return err
	}
	req.Header.Set("Coder-Session-Token", c.Token)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	// Status errors are stored in the observer ConfigMap. Never copy
	// arbitrary response bodies into account history or logs.
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fmt.Errorf("coder HTTP %d", resp.StatusCode)
	}
	const maximum = 1 << 20
	data, err := io.ReadAll(io.LimitReader(resp.Body, maximum+1))
	if err != nil {
		return fmt.Errorf("read Coder response: %w", err)
	}
	if len(data) > maximum {
		return fmt.Errorf("Coder response too large")
	}
	return json.Unmarshal(data, out)
}

// Workspace returns the small ownership and latest-build shape needed to
// prove that a stop targets the configured account and current build.
type Workspace struct {
	ID          string `json:"id"`
	OwnerID     string `json:"owner_id"`
	LatestBuild *Build `json:"latest_build"`
}

func (c *CoderClient) Workspace(ctx context.Context, workspaceID string) (Workspace, error) {
	var ws Workspace
	if err := c.do(ctx, http.MethodGet, "/api/v2/workspaces/"+url.PathEscape(workspaceID), nil, &ws); err != nil {
		return Workspace{}, err
	}
	if ws.LatestBuild == nil {
		return Workspace{}, fmt.Errorf("workspace %s has no latest build", workspaceID)
	}
	return ws, nil
}

// SuspendUser pauses a Coder account by its trusted UUID. It is only used by
// the single-account offboard path after Policy reports the whole account
// disabled; exchange-only revocation never calls it.
func (c *CoderClient) SuspendUser(ctx context.Context, userID string) (string, error) {
	var out struct {
		Status string `json:"status"`
	}
	if err := c.do(ctx, http.MethodPut, "/api/v2/users/"+url.PathEscape(userID)+"/status/suspend", map[string]any{}, &out); err != nil {
		return "", err
	}
	return out.Status, nil
}

// UserStatus reads back the account status after a suspend request. The
// offboard executor requires the readback, not just the write response.
func (c *CoderClient) UserStatus(ctx context.Context, userID string) (string, error) {
	var out struct {
		Status string `json:"status"`
	}
	if err := c.do(ctx, http.MethodGet, "/api/v2/users/"+url.PathEscape(userID), nil, &out); err != nil {
		return "", err
	}
	return out.Status, nil
}

// Coder v2.38.7 takes a workspace ID but no expected build on a stop.
// Keep GET and POST next to one another; this narrows the race window but
// cannot make two independent Coder API calls atomic.
func (c *CoderClient) Stop(ctx context.Context, target StopTarget) (string, error) {
	if target.WorkspaceID == "" || target.OwnerID == "" || target.BuildID == "" {
		return "", ErrStale
	}
	ws, err := c.Workspace(ctx, target.WorkspaceID)
	if err != nil {
		return "", err
	}
	build := ws.LatestBuild
	if ws.ID != target.WorkspaceID || ws.OwnerID != target.OwnerID ||
		build.WorkspaceID != target.WorkspaceID || build.ID != target.BuildID || build.Transition != "start" {
		return "", ErrStale
	}
	switch build.Status {
	case "pending", "starting", "running":
	default:
		return "", ErrStale
	}
	var out Build
	if err := c.do(ctx, http.MethodPost, "/api/v2/workspaces/"+url.PathEscape(target.WorkspaceID)+"/builds",
		map[string]string{"transition": "stop"}, &out); err != nil {
		return "", err
	}
	if out.ID == "" || out.WorkspaceID != target.WorkspaceID || out.Transition != "stop" {
		return "", fmt.Errorf("unexpected Coder stop response for workspace %s", target.WorkspaceID)
	}
	return out.ID, nil
}
