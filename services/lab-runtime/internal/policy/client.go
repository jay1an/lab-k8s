package policy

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

const responseLimit = 8 << 20

// Client calls the internal listener with a role-specific bearer token.
type Client struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

// New builds a runtime client.
func New(baseURL, token string) *Client {
	return &Client{
		BaseURL: strings.TrimSuffix(baseURL, "/"),
		Token:   token,
		HTTP:    &http.Client{Timeout: 15 * time.Second},
	}
}

// Error is a non-2xx response.
type Error struct {
	Status int
	Body   string
}

func (e *Error) Error() string {
	body := e.Body
	if len(body) > 300 {
		body = body[:300]
	}
	return fmt.Sprintf("policy service returned %d: %s", e.Status, body)
}

// NotFound reports a 404.
func (e *Error) NotFound() bool { return e.Status == http.StatusNotFound }

// ErrNotModified means the caller already has the newest revision.
var ErrNotModified = fmt.Errorf("desired state is not newer than the applied revision")

func (c *Client) do(ctx context.Context, method, path string, body []byte, out any) (int, error) {
	u, err := url.Parse(c.BaseURL)
	if err != nil {
		return 0, fmt.Errorf("parse policy url: %w", err)
	}
	full := strings.TrimSuffix(u.Path, "/") + path
	if base, query, ok := strings.Cut(full, "?"); ok {
		u.Path, u.RawQuery = base, query
	} else {
		u.Path = full
	}
	var reader io.Reader
	if body != nil {
		reader = bytes.NewReader(body)
	}
	req, err := http.NewRequestWithContext(ctx, method, u.String(), reader)
	if err != nil {
		return 0, err
	}
	req.Header.Set("Accept", "application/json")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return 0, fmt.Errorf("call policy %s %s: %w", method, path, err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, responseLimit+1))
	if err != nil {
		return resp.StatusCode, fmt.Errorf("read policy response: %w", err)
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return resp.StatusCode, &Error{Status: resp.StatusCode, Body: strings.TrimSpace(string(raw))}
	}
	// Never accept a valid JSON prefix of a truncated response. Reports
	// without a response schema may legitimately receive 204.
	if len(raw) > responseLimit {
		return resp.StatusCode, fmt.Errorf("policy response exceeds %d bytes", responseLimit)
	}
	if out == nil {
		return resp.StatusCode, nil
	}
	if trimmed := bytes.TrimSpace(raw); len(trimmed) == 0 || bytes.Equal(trimmed, []byte("null")) {
		return resp.StatusCode, fmt.Errorf("missing policy response document")
	}
	if err := json.Unmarshal(raw, out); err != nil {
		return resp.StatusCode, fmt.Errorf("decode policy response: %w", err)
	}
	return resp.StatusCode, nil
}
