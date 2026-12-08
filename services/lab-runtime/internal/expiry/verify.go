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

// HTTPVerifier calls W2's protected secondary stop-intent endpoint. The route
// is frozen with W2; a 404/parse error is a hard error (fail closed), never an
// implicit stop or conversion.
type HTTPVerifier struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

func NewHTTPVerifier(baseURL, token string) *HTTPVerifier {
	return &HTTPVerifier{BaseURL: strings.TrimSuffix(baseURL, "/"), Token: token,
		HTTP: &http.Client{Timeout: 15 * time.Second}}
}

func (v *HTTPVerifier) Verify(ctx context.Context, c Candidate) (Verification, error) {
	body, _ := json.Marshal(map[string]any{
		"owner_id": c.OwnerID, "workspace_id": c.WorkspaceID, "namespace": c.Namespace,
		"build_id": c.BuildID, "reservation_id": c.ReservationID, "grant_id": c.GrantID,
		"spec_revision": c.SpecRevision, "expires_at": c.ExpiresAt,
	})
	req, err := http.NewRequestWithContext(ctx, http.MethodPost,
		v.BaseURL+"/internal/v1/gpu/extra-lease/verify", bytes.NewReader(body))
	if err != nil {
		return Verification{}, err
	}
	req.Header.Set("Authorization", "Bearer "+v.Token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := v.HTTP.Do(req)
	if err != nil {
		return Verification{}, err
	}
	defer resp.Body.Close()
	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return Verification{}, fmt.Errorf("expiry verify HTTP %d: %s", resp.StatusCode, strings.TrimSpace(string(data)))
	}
	var out Verification
	if err := json.Unmarshal(data, &out); err != nil {
		return Verification{}, fmt.Errorf("decode expiry verify: %w", err)
	}
	if out.Action == "" {
		return Verification{}, fmt.Errorf("expiry verify returned no action")
	}
	switch out.Action {
	case "stop", "converted", "renewed", "stale", "no_op":
	default:
		return Verification{}, fmt.Errorf("expiry verify returned unknown action %q", out.Action)
	}
	return out, nil
}

var _ Verifier = (*HTTPVerifier)(nil)
var _ = url.PathEscape
