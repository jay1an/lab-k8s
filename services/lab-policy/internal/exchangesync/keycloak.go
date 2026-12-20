package exchangesync

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// HTTPDoer is intentionally tiny so tests can use httptest and production can
// use a token-refreshing transport without leaking Keycloak credentials.
type HTTPDoer interface {
	Do(*http.Request) (*http.Response, error)
}

// KeycloakError classifies failures. Network/timeouts, 429 and 5xx are safe to
// retry; 4xx are configuration/authorization failures.
type KeycloakError struct {
	Code      int
	Path      string
	Retryable bool
	Err       error
}

func (e *KeycloakError) Error() string {
	if e.Err != nil {
		return fmt.Sprintf("keycloak %s: %v", e.Path, e.Err)
	}
	return fmt.Sprintf("keycloak %s returned HTTP %d", e.Path, e.Code)
}
func (e *KeycloakError) Unwrap() error { return e.Err }

type Keycloak struct {
	base   string
	token  string
	client HTTPDoer
}

func NewKeycloak(adminURL, token string, client HTTPDoer, timeout time.Duration) *Keycloak {
	if client == nil {
		if timeout <= 0 {
			timeout = 5 * time.Second
		}
		client = &http.Client{Timeout: timeout}
	}
	return &Keycloak{base: strings.TrimRight(adminURL, "/"), token: token, client: client}
}

type kcUser struct {
	ID      string `json:"id"`
	Enabled *bool  `json:"enabled"`
}

func (k *Keycloak) get(ctx context.Context, path string) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, k.base+path, nil)
	if err != nil {
		return nil, &KeycloakError{Path: path, Retryable: false, Err: err}
	}
	if k.token != "" {
		req.Header.Set("Authorization", "Bearer "+k.token)
	}
	resp, err := k.client.Do(req)
	if err != nil {
		return nil, &KeycloakError{Path: path, Retryable: true, Err: err}
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return nil, &KeycloakError{Path: path, Retryable: true, Err: err}
	}
	if resp.StatusCode != http.StatusOK {
		return nil, &KeycloakError{Path: path, Code: resp.StatusCode, Retryable: resp.StatusCode == 429 || resp.StatusCode >= 500}
	}
	return body, nil
}

// User reads exactly the stored strong subject (Keycloak user id), never a
// username/email lookup. enabled must be an explicit JSON boolean.
func (k *Keycloak) User(ctx context.Context, subject string) (kcUser, error) {
	path := "/users/" + url.PathEscape(subject)
	body, err := k.get(ctx, path)
	if err != nil {
		return kcUser{}, err
	}
	var user kcUser
	if err := json.Unmarshal(body, &user); err != nil {
		return kcUser{}, &KeycloakError{Path: path, Retryable: true, Err: err}
	}
	if user.ID == "" || user.Enabled == nil {
		return kcUser{}, &KeycloakError{Path: path, Retryable: false, Err: fmt.Errorf("user response lacks exact id or strict enabled boolean")}
	}
	return user, nil
}

type kcGroup struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Path string `json:"path"`
}

func (k *Keycloak) IsGroupMember(ctx context.Context, subject, want string) (bool, error) {
	first := 0
	const pageSize = 100
	const maxFirst = 1_000_000
	for first < maxFirst {
		q := url.Values{}
		q.Set("briefRepresentation", "true")
		q.Set("first", fmt.Sprintf("%d", first))
		q.Set("max", fmt.Sprintf("%d", pageSize))
		path := "/users/" + url.PathEscape(subject) + "/groups?" + q.Encode()
		body, err := k.get(ctx, path)
		if err != nil {
			return false, err
		}
		var groups []kcGroup
		if err := json.Unmarshal(body, &groups); err != nil {
			return false, &KeycloakError{Path: path, Retryable: true, Err: err}
		}
		for _, g := range groups {
			if groupMatches(g, want) {
				return true, nil
			}
		}
		if len(groups) < pageSize {
			return false, nil
		}
		first += len(groups)
	}
	return false, &KeycloakError{Path: "/groups", Retryable: false, Err: fmt.Errorf("group pagination limit exceeded")}
}

func groupMatches(g kcGroup, want string) bool {
	if strings.HasPrefix(want, "/") {
		return g.Path == want
	}
	return g.Name == want || g.Path == "/"+want
}
