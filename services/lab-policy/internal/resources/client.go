// Package resources is the bounded HTTP client for the lab resource service.
// It never accepts a caller-supplied address and never forwards a redirect with
// its credential.
package resources

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"time"
)

const maxBody = 2 << 20

// Client reads the read-only cluster snapshot.
type Client struct {
	baseURL string
	token   string
	http    *http.Client
}

// New validates the configured base URL and builds the client.
func New(baseURL, token string) (*Client, error) {
	u, err := url.Parse(baseURL)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" || u.User != nil {
		return nil, fmt.Errorf("resources: LAB_POLICY_RESOURCES_URL must be an http(s) URL without userinfo")
	}
	if token == "" {
		return nil, fmt.Errorf("resources: LAB_POLICY_RESOURCES_TOKEN is required")
	}
	return &Client{baseURL: u.String(), token: token, http: &http.Client{
		Timeout: 3 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}}, nil
}

// Snapshot fetches GET /internal/v1/resources/snapshot.
func (c *Client) Snapshot(ctx context.Context) (json.RawMessage, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.baseURL+"/internal/v1/resources/snapshot", nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("Accept", "application/json")
	req.Header.Set("X-Lab-GPU-Details", "1")
	resp, err := c.http.Do(req)
	if err != nil {
		return nil, fmt.Errorf("resources: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("resources: status %d", resp.StatusCode)
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, maxBody+1))
	if err != nil {
		return nil, fmt.Errorf("resources: read: %w", err)
	}
	if len(body) > maxBody {
		return nil, fmt.Errorf("resources: response exceeds %d bytes", maxBody)
	}
	return json.RawMessage(body), nil
}
