// Package members implements the lab realm's small, fixed set of account operations.
// All errors are safe constants. Upstream bodies, credentials and tokens must
// never reach the browser, logs, generic request replay or the audit ledger.
package members

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/google/uuid"
)

const realm = "/admin/realms/lab-candidate"
const tokenURL = "/realms/lab-candidate/protocol/openid-connect/token"
const clusterURL = "http://keycloak.lab-idp-candidate.svc.cluster.local:8080"

var (
	ErrDirectory = errors.New("member directory unavailable")
	ErrMismatch  = errors.New("member identity mismatch")
	errRejected  = errors.New("directory rejected member update")
	ErrName      = errors.New("display name rejected")
	ErrPassword  = errors.New("initial password rejected")
	ErrTaken     = errors.New("member name in use")
)

type Directory struct {
	base       string
	http       *http.Client
	credential func() (string, error)
	groups     map[string]uuid.UUID
}

// Load uses a separate, read-only projected volume. Reload the client secret
// at each token request to allow operator rotation without copying it to env.
func Load(dir, base string) (*Directory, error) {
	if base == "" {
		base = clusterURL
	}
	if base != clusterURL {
		// An isolated integration test can target its own loopback IdP only.
		u, err := url.Parse(base)
		if err != nil || u.Scheme != "http" || u.Hostname() != "127.0.0.1" || u.Port() == "" || base != "http://"+u.Host {
			return nil, ErrDirectory
		}
	}
	secret := func() (string, error) {
		raw, err := os.ReadFile(filepath.Join(dir, "client-secret"))
		if err != nil || len(raw) < 32 || len(raw) > 512 {
			return "", ErrDirectory
		}
		return string(raw), nil
	}
	if _, err := secret(); err != nil {
		return nil, err
	}
	groups := map[string]uuid.UUID{}
	for _, role := range []string{"student", "teacher"} {
		raw, err := os.ReadFile(filepath.Join(dir, role))
		id, parseErr := uuid.Parse(string(raw))
		if err != nil || parseErr != nil || id == uuid.Nil {
			return nil, ErrDirectory
		}
		groups[role] = id
	}
	if groups["student"] == groups["teacher"] {
		return nil, ErrDirectory
	}
	return newDirectory(base, secret, groups), nil
}

func newDirectory(base string, credential func() (string, error), groups map[string]uuid.UUID) *Directory {
	// The cluster service has a fixed origin. Never use a proxy or follow redirects.
	client := &http.Client{Timeout: 6 * time.Second, Transport: &http.Transport{
		MaxIdleConnsPerHost: 2, IdleConnTimeout: 30 * time.Second,
	}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	return &Directory{base: base, credential: credential, groups: groups, http: client}
}

type Client struct {
	dir   *Directory
	token string
}

func (d *Directory) Connect(ctx context.Context) (*Client, error) {
	secret, err := d.credential()
	if err != nil {
		return nil, ErrDirectory
	}
	form := url.Values{"client_id": {"lab-member-provisioner"}, "grant_type": {"client_credentials"}, "client_secret": {secret}}
	c := &Client{dir: d}
	var result struct {
		AccessToken string `json:"access_token"`
	}
	if err = c.do(ctx, http.MethodPost, tokenURL, form, &result, http.StatusOK); err != nil || result.AccessToken == "" {
		return nil, ErrDirectory
	}
	c.token = result.AccessToken
	return c, nil
}

func (c *Client) do(ctx context.Context, method, path string, input, out any, expected int) error {
	var body io.Reader
	contentType := "application/json"
	if form, ok := input.(url.Values); ok {
		body = strings.NewReader(form.Encode())
		contentType = "application/x-www-form-urlencoded"
	} else if input != nil {
		data, err := json.Marshal(input)
		if err != nil {
			return ErrDirectory
		}
		body = bytes.NewReader(data)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.dir.base+path, body)
	if err != nil {
		return ErrDirectory
	}
	req.Header.Set("Accept", "application/json")
	if body != nil {
		req.Header.Set("Content-Type", contentType)
	}
	if c.token != "" {
		req.Header.Set("Authorization", "Bearer "+c.token)
	}
	resp, err := c.dir.http.Do(req)
	if err != nil {
		return ErrDirectory
	}
	defer resp.Body.Close()
	if resp.StatusCode != expected {
		if path == realm+"/users" && method == http.MethodPost && resp.StatusCode == 409 {
			return ErrTaken
		}
		if method == http.MethodPut && resp.StatusCode == 400 {
			return errRejected
		}
		return ErrDirectory
	}
	if out != nil {
		data, err := io.ReadAll(io.LimitReader(resp.Body, 128<<10))
		if err != nil || json.Unmarshal(data, out) != nil {
			return ErrDirectory
		}
	}
	return nil
}
