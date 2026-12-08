package expiry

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

// HTTPCandidateSource reads W2's internal expiry snapshot. The endpoint is
// kept isolated so W2 can freeze the path without changing the processor.
type HTTPCandidateSource struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

func NewHTTPCandidateSource(baseURL, token string) *HTTPCandidateSource {
	return &HTTPCandidateSource{BaseURL: strings.TrimSuffix(baseURL, "/"), Token: token,
		HTTP: &http.Client{Timeout: 15 * time.Second}}
}

func (s *HTTPCandidateSource) Candidates(ctx context.Context) (Snapshot, error) {
	u := s.BaseURL + "/internal/v1/gpu/extra-expirations"
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
	if err != nil {
		return Snapshot{}, err
	}
	req.Header.Set("Authorization", "Bearer "+s.Token)
	resp, err := s.HTTP.Do(req)
	if err != nil {
		return Snapshot{}, err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		return Snapshot{}, fmt.Errorf("expiry snapshot HTTP %d: %s", resp.StatusCode, strings.TrimSpace(string(body)))
	}
	var out Snapshot
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return Snapshot{}, fmt.Errorf("decode expiry snapshot: %w", err)
	}
	if out.Before.IsZero() {
		return Snapshot{}, fmt.Errorf("expiry snapshot has no before timestamp")
	}
	for i := range out.Candidates {
		if err := out.Candidates[i].Validate(); err != nil {
			return Snapshot{}, fmt.Errorf("expiry snapshot item %d: %w", i, err)
		}
	}
	return out, nil
}

var _ Source = (*HTTPCandidateSource)(nil)
var _ = url.PathEscape
