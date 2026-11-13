// Package policy is the W3 client for the W2 policy service.
//
// The wire format is not invented here: request/response fields, the service
// envelope and the HMAC canonical string are copied from the v1.0 contract that
// W2 actually implements in services/lab-policy (see contracts/lab-platform.openapi.yaml,
// internal/httpapi and internal/auth). v1.1 will replace the per-user
// desired-state fetch with a bulk endpoint and add a read-only admission
// decision; those two gaps are isolated in this package.
package policy

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

// DefaultPrefix is the router prefix W2 mounts today. The ADR wants internal
// routes off the browser-facing gateway; until W2 moves them, the prefix stays
// configurable so a deployment can point either way without code changes.
const DefaultPrefix = "/api/v2/lab/platform"

// Spec is W2's canonical compute request. Units are fixed by CONTRACT.md.
type Spec struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUStandard   int   `json:"gpu_standard"`
	GPUPremium    int   `json:"gpu_premium"`
	ScratchBytes  int64 `json:"scratch_bytes,omitempty"`
}

// Fits reports whether s is within limit in every dimension.
func (s Spec) Fits(limit Spec) bool {
	return s.CPUMillicores <= limit.CPUMillicores &&
		s.MemoryBytes <= limit.MemoryBytes &&
		s.GPUStandard <= limit.GPUStandard &&
		s.GPUPremium <= limit.GPUPremium &&
		s.ScratchBytes <= limit.ScratchBytes
}

// Add sums two specs.
func (s Spec) Add(o Spec) Spec {
	return Spec{
		CPUMillicores: s.CPUMillicores + o.CPUMillicores,
		MemoryBytes:   s.MemoryBytes + o.MemoryBytes,
		GPUStandard:   s.GPUStandard + o.GPUStandard,
		GPUPremium:    s.GPUPremium + o.GPUPremium,
		ScratchBytes:  s.ScratchBytes + o.ScratchBytes,
	}
}

// TotalGPUs is the whole-card count.
func (s Spec) TotalGPUs() int { return s.GPUStandard + s.GPUPremium }

// Budget is W2's per-user ceiling. Every field is a pointer because a nil value
// means "not configured"; it must be projected as an explicit zero, never
// omitted, or a new account would silently become unlimited.
type Budget struct {
	CPUMillicores *int64 `json:"cpu_millicores"`
	MemoryBytes   *int64 `json:"memory_bytes"`
	GPUStandard   *int   `json:"gpu_standard"`
	GPUPremium    *int   `json:"gpu_premium"`
	MaxWorkspaces *int   `json:"max_workspaces"`
	ScratchBytes  *int64 `json:"scratch_bytes"`
	HomeBytes     *int64 `json:"home_bytes"`
}

// Value resolves nil to zero.
func (b Budget) Value() (cpu, memory int64, gpuStandard, gpuPremium, workspaces int, scratch int64) {
	cpu = derefInt64(b.CPUMillicores)
	memory = derefInt64(b.MemoryBytes)
	gpuStandard = derefInt(b.GPUStandard)
	gpuPremium = derefInt(b.GPUPremium)
	workspaces = derefInt(b.MaxWorkspaces)
	scratch = derefInt64(b.ScratchBytes)
	return
}

func derefInt64(p *int64) int64 {
	if p == nil {
		return 0
	}
	return *p
}

func derefInt(p *int) int {
	if p == nil {
		return 0
	}
	return *p
}

// Counters is accumulated usage or reservation.
type Counters struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUStandard   int64 `json:"gpu_standard"`
	GPUPremium    int64 `json:"gpu_premium"`
	Workspaces    int64 `json:"workspaces"`
	ScratchBytes  int64 `json:"scratch_bytes"`
	HomeBytes     int64 `json:"home_bytes"`
}

// Grant is a time-boxed allowance. Its state is derived from the clock, so an
// expired grant can never be used even if a sweeper job missed it.
type Grant struct {
	ID            string     `json:"id"`
	SubjectID     string     `json:"subject_id"`
	Pool          string     `json:"pool"`
	MaxSpec       Spec       `json:"max_spec"`
	MaxUses       int        `json:"max_uses"`
	MaxConcurrent int        `json:"max_concurrent"`
	UsesConsumed  int        `json:"uses_consumed"`
	WorkspaceID   *string    `json:"workspace_id,omitempty"`
	ValidFrom     time.Time  `json:"valid_from"`
	ValidUntil    time.Time  `json:"valid_until"`
	RevokedAt     *time.Time `json:"revoked_at,omitempty"`
}

// Active reports whether the grant may still raise the ceiling at now.
func (g Grant) Active(now time.Time) bool {
	if g.RevokedAt != nil {
		return false
	}
	return !now.Before(g.ValidFrom) && now.Before(g.ValidUntil)
}

// PolicySnapshot is W2's read-only admission view. A positive snapshot is not a
// reservation and never consumes quota.
type PolicySnapshot struct {
	Subject struct {
		CoderUserID string `json:"coder_user_id"`
		Username    string `json:"username"`
		Tier        string `json:"tier"`
		Status      string `json:"status"`
	} `json:"subject"`
	Limits          Budget    `json:"limits"`
	Usage           Counters  `json:"usage"`
	Reserved        Counters  `json:"reserved"`
	EffectiveGrants []Grant   `json:"effective_grants"`
	HomeReady       bool      `json:"home_ready"`
	PoolsAllowed    []string  `json:"pools_allowed"`
	Revision        int64     `json:"revision"`
	ObservedAt      time.Time `json:"observed_at"`
}

// Allowance is the ceiling for a pool: the configured budget plus the largest
// active grant that covers the pool. It mirrors W2's engine ("a grant raises the
// ceiling by its own max spec, never to infinity"). W2 stays authoritative for
// whether the grant is usable; this is only the admission ceiling.
func (s PolicySnapshot) Allowance(pool string, now time.Time) Spec {
	cpu, memory, gpuStandard, gpuPremium, _, scratch := s.Limits.Value()
	limit := Spec{CPUMillicores: cpu, MemoryBytes: memory, GPUStandard: gpuStandard, GPUPremium: gpuPremium, ScratchBytes: scratch}
	best := Spec{}
	for _, grant := range s.EffectiveGrants {
		if grant.Pool != pool || !grant.Active(now) {
			continue
		}
		if grant.MaxSpec.CPUMillicores > best.CPUMillicores ||
			(grant.MaxSpec.CPUMillicores == best.CPUMillicores && grant.MaxSpec.MemoryBytes > best.MemoryBytes) ||
			(grant.MaxSpec.CPUMillicores == best.CPUMillicores && grant.MaxSpec.MemoryBytes == best.MemoryBytes &&
				grant.MaxSpec.TotalGPUs() > best.TotalGPUs()) {
			best = grant.MaxSpec
		}
	}
	return limit.Add(best)
}

// WorkspaceBinding is W2's trusted workspace -> user -> namespace -> spec link.
type WorkspaceBinding struct {
	WorkspaceID       string    `json:"workspace_id"`
	WorkspaceName     string    `json:"workspace_name,omitempty"`
	CoderUserID       string    `json:"coder_user_id"`
	TemplateID        string    `json:"template_id"`
	TemplateVersionID string    `json:"template_version_id"`
	Namespace         string    `json:"namespace"`
	Pool              string    `json:"pool,omitempty"`
	Spec              Spec      `json:"spec"`
	ReservationID     string    `json:"reservation_id"`
	BuildID           *string   `json:"build_id,omitempty"`
	RegisteredAt      time.Time `json:"registered_at"`
}

// NamespaceDesired is W2's projected quota for one user.
type NamespaceDesired struct {
	CoderUserID string            `json:"coder_user_id"`
	Namespace   string            `json:"namespace"`
	Revision    int64             `json:"revision"`
	Quota       Budget            `json:"quota"`
	Labels      map[string]string `json:"labels"`
}

// UsageEntry is one observed running workload reported back to W2.
type UsageEntry struct {
	WorkspaceID string    `json:"workspace_id"`
	CoderUserID string    `json:"coder_user_id"`
	Namespace   string    `json:"namespace"`
	Spec        Spec      `json:"spec"`
	Source      string    `json:"source"`
	ObservedAt  time.Time `json:"observed_at"`
}

// ReleaseReason is one of W2's enumerated reasons.
type ReleaseReason string

const (
	ReleaseBuildFailed ReleaseReason = "build_failed"
	ReleaseReclaimed   ReleaseReason = "reclaimed"
	ReleaseStopped     ReleaseReason = "stopped"
	ReleaseSuperseded  ReleaseReason = "superseded"
)

// Client talks to the policy service with W2's signed service envelope.
type Client struct {
	BaseURL string
	Prefix  string
	Secret  []byte
	Service string
	// Admin marks the envelope as a platform-admin action. Only trusted
	// callers (the broker or a test harness) set it; browsers cannot.
	Admin string
	// Subject is the default subject for calls that act on behalf of a person
	// (admin routes). Browsers never reach these routes.
	Subject string
	HTTP    *http.Client
	Now     func() time.Time
	Nonce   func() string
}

// New builds a client.
func New(baseURL string, secret []byte, service string) *Client {
	return &Client{
		BaseURL: strings.TrimSuffix(baseURL, "/"),
		Prefix:  DefaultPrefix,
		Secret:  secret,
		Service: service,
		HTTP:    &http.Client{Timeout: 10 * time.Second},
	}
}

// Canonical is the exact string W2 signs (internal/auth.Canonical). Both sides
// must produce byte-identical output; the test pins a fixed vector.
func Canonical(method, path, timestamp, nonce, subject, service, admin string, body []byte) string {
	sum := sha256.Sum256(body)
	return strings.Join([]string{
		strings.ToUpper(method), path, timestamp, nonce, subject, service, admin, hex.EncodeToString(sum[:]),
	}, "\n")
}

// Sign returns the hex HMAC of the canonical request.
func (c *Client) Sign(method, path, timestamp, nonce, subject, admin string, body []byte) string {
	mac := hmac.New(sha256.New, c.Secret)
	mac.Write([]byte(Canonical(method, path, timestamp, nonce, subject, c.Service, admin, body)))
	return hex.EncodeToString(mac.Sum(nil))
}

func (c *Client) prefix() string {
	if c.Prefix == "" {
		return DefaultPrefix
	}
	return strings.TrimSuffix(c.Prefix, "/")
}

func (c *Client) clock() time.Time {
	if c.Now != nil {
		return c.Now().UTC()
	}
	return time.Now().UTC()
}

// Do performs one signed request. subject is the user the call is about; the
// service identity is this client. W2 rejects a body that does not match the
// signature, so the body is signed verbatim.
func (c *Client) Do(ctx context.Context, method, path, subject string, body []byte, out any) (int, error) {
	u, err := url.Parse(c.BaseURL)
	if err != nil {
		return 0, fmt.Errorf("parse policy base url: %w", err)
	}
	fullPath := c.prefix() + path
	timestamp := c.clock().Format(time.RFC3339)
	nonceValue := DefaultNonce()
	if c.Nonce != nil {
		nonceValue = c.Nonce()
	}
	if subject == "" {
		subject = c.Subject
	}
	admin := c.Admin
	if admin == "" {
		admin = "0"
	}
	signature := c.Sign(method, fullPath, timestamp, nonceValue, subject, admin, body)

	u.Path = strings.TrimSuffix(u.Path, "/") + fullPath
	req, err := http.NewRequestWithContext(ctx, method, u.String(), strings.NewReader(string(body)))
	if err != nil {
		return 0, err
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("X-Lab-Service", c.Service)
	req.Header.Set("X-Lab-Admin", admin)
	req.Header.Set("X-Lab-Timestamp", timestamp)
	req.Header.Set("X-Lab-Nonce", nonceValue)
	req.Header.Set("X-Lab-Signature", signature)
	if subject != "" {
		req.Header.Set("X-Lab-Subject", subject)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return 0, fmt.Errorf("call policy %s %s: %w", method, fullPath, err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if err != nil {
		return resp.StatusCode, fmt.Errorf("read policy response: %w", err)
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return resp.StatusCode, &Error{Status: resp.StatusCode, Body: strings.TrimSpace(string(raw))}
	}
	if out != nil && len(raw) > 0 {
		if err := json.Unmarshal(raw, out); err != nil {
			return resp.StatusCode, fmt.Errorf("decode policy response: %w", err)
		}
	}
	return resp.StatusCode, nil
}

// Error is a non-2xx policy response.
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

// NotFound reports a 404, which callers treat as "no record yet".
func (e *Error) NotFound() bool { return e.Status == http.StatusNotFound }

// NamespaceDesired fetches the projected quota for one user.
//
// This is the v1.0 single-user endpoint. A bulk endpoint is part of the v1.1
// proposal; until it exists the controller needs a user directory.
func (c *Client) NamespaceDesired(ctx context.Context, userID string) (NamespaceDesired, error) {
	out := NamespaceDesired{}
	path := "/internal/v1/namespace-desired-state/" + url.PathEscape(userID)
	_, err := c.Do(ctx, http.MethodGet, path, userID, nil, &out)
	return out, err
}

// Snapshot fetches the read-only admission view.
func (c *Client) Snapshot(ctx context.Context, userID string) (PolicySnapshot, error) {
	out := PolicySnapshot{}
	path := "/internal/v1/snapshot/" + url.PathEscape(userID)
	_, err := c.Do(ctx, http.MethodGet, path, userID, nil, &out)
	return out, err
}

// Binding fetches the trusted workspace binding.
func (c *Client) Binding(ctx context.Context, workspaceID string) (WorkspaceBinding, error) {
	out := WorkspaceBinding{}
	path := "/internal/v1/bindings/" + url.PathEscape(workspaceID)
	_, err := c.Do(ctx, http.MethodGet, path, "", nil, &out)
	return out, err
}

// PostJSON posts an arbitrary body to an internal route. It exists for the
// endpoints W2 has not implemented yet, so the caller controls whether it is
// enabled at all.
func (c *Client) PostJSON(ctx context.Context, path string, body any, out any) (int, error) {
	return c.SendJSON(ctx, http.MethodPost, path, body, out)
}

// SendJSON sends a body with an explicit method and the caller's service
// envelope (admin flag included).
func (c *Client) SendJSON(ctx context.Context, method, path string, body any, out any) (int, error) {
	raw, err := json.Marshal(body)
	if err != nil {
		return 0, err
	}
	return c.Do(ctx, method, path, "", raw, out)
}

// ReportUsage reports observed workloads. W2 answers 202 with accepted count.
func (c *Client) ReportUsage(ctx context.Context, entries []UsageEntry) (ReportResult, error) {
	out := ReportResult{}
	body, err := json.Marshal(map[string]any{"entries": entries})
	if err != nil {
		return out, err
	}
	_, err = c.Do(ctx, http.MethodPost, "/internal/v1/usage", "", body, &out)
	return out, err
}

// ReportResult is W2's usage acknowledgement.
type ReportResult struct {
	Accepted int          `json:"accepted"`
	Rejected int          `json:"rejected"`
	Drifts   []UsageDrift `json:"drifts"`
}

// UsageDrift is one ledger/object mismatch reported by W2.
type UsageDrift struct {
	WorkspaceID string `json:"workspace_id"`
	Kind        string `json:"kind"`
	Detail      string `json:"detail"`
}

// ReleaseWorkspace tells W2 that a workspace no longer consumes capacity.
func (c *Client) ReleaseWorkspace(ctx context.Context, workspaceID string, reason ReleaseReason) (bool, error) {
	if reason == "" {
		reason = ReleaseStopped
	}
	body, err := json.Marshal(map[string]string{"reason": string(reason)})
	if err != nil {
		return false, err
	}
	out := struct {
		Released bool `json:"released"`
	}{}
	_, err = c.Do(ctx, http.MethodPost, "/internal/v1/workspaces/"+url.PathEscape(workspaceID)+"/released", "", body, &out)
	return out.Released, err
}

// DefaultNonce is a collision-resistant nonce source. W2 rejects replays, so
// each call must differ.
func DefaultNonce() string {
	var buf [12]byte
	if _, err := rand.Read(buf[:]); err == nil {
		return hex.EncodeToString(buf[:])
	}
	return strconv.FormatInt(time.Now().UnixNano(), 36)
}
