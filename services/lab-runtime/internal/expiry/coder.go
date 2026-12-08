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
		HTTP: &http.Client{Timeout: 20 * time.Second}}
}

type coderError struct {
	Status int
	Body   string
}

func (e *coderError) Error() string { return fmt.Sprintf("coder HTTP %d: %s", e.Status, e.Body) }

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
	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return &coderError{Status: resp.StatusCode, Body: strings.TrimSpace(string(data))}
	}
	if out == nil {
		return nil
	}
	if len(data) == 0 {
		return nil
	}
	return json.Unmarshal(data, out)
}

// LatestBuild returns the workspace's current/latest build.
func (c *CoderClient) LatestBuild(ctx context.Context, workspaceID string) (Build, error) {
	var ws struct {
		LatestBuild *Build `json:"latest_build"`
	}
	if err := c.do(ctx, http.MethodGet, "/api/v2/workspaces/"+url.PathEscape(workspaceID), nil, &ws); err != nil {
		return Build{}, err
	}
	if ws.LatestBuild == nil {
		return Build{}, fmt.Errorf("workspace %s has no latest build", workspaceID)
	}
	return *ws.LatestBuild, nil
}

// Stop submits the official stop transition. The expected build is checked by
// the caller before this write; recording the returned stop build makes a
// repeated delivery harmless.
func (c *CoderClient) Stop(ctx context.Context, workspaceID, expectedBuildID string) (string, error) {
	var out Build
	if err := c.do(ctx, http.MethodPost, "/api/v2/workspaces/"+url.PathEscape(workspaceID)+"/builds",
		map[string]any{"transition": "stop"}, &out); err != nil {
		return "", err
	}
	if out.ID == "" {
		return "", fmt.Errorf("coder stop for %s returned no build id", workspaceID)
	}
	return out.ID, nil
}
