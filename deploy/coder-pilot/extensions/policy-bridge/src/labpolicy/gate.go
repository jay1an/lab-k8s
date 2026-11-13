// Package labpolicy connects Coder to the lab policy service. It carries the
// verified Coder identity to the service, enforces admission inside the build
// transaction, and proxies the user-facing platform API on the same origin.
package labpolicy

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/google/uuid"

	"github.com/coder/coder/v2/coderd/database"
	"github.com/coder/coder/v2/coderd/httpmw"
	"github.com/coder/coder/v2/coderd/policy"
	"github.com/coder/coder/v2/coderd/rbac"
	"github.com/coder/coder/v2/coderd/wsbuilder"
)

// Config is read from the environment of the Coder server process.
type Config struct {
	BaseURL   string // e.g. http://127.0.0.1:8099
	Secret    []byte
	ServiceID string
	Timeout   time.Duration
}

// NewFromEnv builds a gate from LAB_POLICY_URL and LAB_POLICY_BRIDGE_SECRET.
// An empty URL disables enforcement and returns nil, which the caller may only
// accept for a deliberately unmanaged deployment.
func NewFromEnv() (*Config, error) {
	base := strings.TrimSpace(os.Getenv("LAB_POLICY_URL"))
	if base == "" {
		return nil, nil
	}
	secret := os.Getenv("LAB_POLICY_BRIDGE_SECRET")
	if len(secret) < 32 {
		return nil, fmt.Errorf("lab-policy: LAB_POLICY_BRIDGE_SECRET must be at least 32 bytes")
	}
	service := os.Getenv("LAB_POLICY_BRIDGE_ID")
	if service == "" {
		service = "coder-policy-bridge"
	}
	return &Config{BaseURL: strings.TrimRight(base, "/"), Secret: []byte(secret),
		ServiceID: service, Timeout: 300 * time.Millisecond}, nil
}

// Gate implements wsbuilder.PolicyGate.
type Gate struct {
	cfg Config
	// reservations maps a build intent to the reservation the service returned.
	// Builds are low frequency, so this stays small; entries are removed when
	// the build completes or is abandoned.
	reservations sync.Map
}

// NewGate wraps a config.
func NewGate(cfg *Config) *Gate { return &Gate{cfg: *cfg} }

// Install creates the gate and registers it as the process-wide build gate.
// It is called once at server startup, before the router serves requests.
func Install(cfg *Config) *Gate {
	g := NewGate(cfg)
	wsbuilder.SetPolicyGate(g)
	return g
}

var _ wsbuilder.PolicyGate = (*Gate)(nil)

// Spec is the canonical resource request derived from template parameters.
type Spec struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUStandard   int   `json:"gpu_standard"`
	GPUPremium    int   `json:"gpu_premium"`
	ScratchBytes  int64 `json:"scratch_bytes,omitempty"`
}

const (
	bytesPerGiB = int64(1) << 30
	// param names of the reviewed workspace template.
	paramCPU     = "cpu"
	paramMemory  = "memory"
	paramGPU     = "gpu_count"
	paramScratch = "scratch_gib"
)

// SpecFromParameters converts the resolved template parameters into canonical
// units. Unknown or malformed parameters fail closed: a template whose
// parameters cannot be understood must not reach the cluster.
func SpecFromParameters(params []database.WorkspaceBuildParameter) (Spec, error) {
	values := map[string]string{}
	for _, p := range params {
		values[p.Name] = p.Value
	}
	cpu, ok := values[paramCPU]
	if !ok {
		return Spec{}, fmt.Errorf("template parameter %q is missing", paramCPU)
	}
	mem, ok := values[paramMemory]
	if !ok {
		return Spec{}, fmt.Errorf("template parameter %q is missing", paramMemory)
	}
	spec := Spec{}
	var err error
	if spec.CPUMillicores, err = parseCPU(cpu); err != nil {
		return Spec{}, err
	}
	if spec.MemoryBytes, err = parseGiB(mem); err != nil {
		return Spec{}, err
	}
	if v, ok := values[paramGPU]; ok && v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 || n > 64 {
			return Spec{}, fmt.Errorf("gpu_count %q is invalid", v)
		}
		spec.GPUStandard = n
	}
	if v, ok := values[paramScratch]; ok && v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 {
			return Spec{}, fmt.Errorf("scratch_gib %q is invalid", v)
		}
		spec.ScratchBytes = int64(n) * bytesPerGiB
	}
	return spec, nil
}

func parseCPU(raw string) (int64, error) {
	s := strings.TrimSpace(raw)
	if strings.HasSuffix(s, "m") {
		n, err := strconv.ParseInt(strings.TrimSuffix(s, "m"), 10, 64)
		if err != nil || n <= 0 {
			return 0, fmt.Errorf("cpu %q is not a positive millicore value", raw)
		}
		return n, nil
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || f <= 0 {
		return 0, fmt.Errorf("cpu %q is not a positive number", raw)
	}
	return int64(f*1000 + 0.5), nil
}

func parseGiB(raw string) (int64, error) {
	s := strings.TrimSuffix(strings.TrimSpace(raw), "Gi")
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || f <= 0 {
		return 0, fmt.Errorf("memory %q is not a positive GiB value", raw)
	}
	return int64(f*float64(bytesPerGiB) + 0.5), nil
}

// PoolFor classifies a spec into its pool.
func PoolFor(s Spec) string {
	switch {
	case s.GPUPremium > 0:
		return "gpu-premium"
	case s.GPUStandard > 0:
		return "gpu-standard"
	default:
		return "cpu"
	}
}

// NamespaceFor mirrors the policy service's derivation exactly.
func NamespaceFor(id uuid.UUID) string {
	return "lab-ws-" + strings.ReplaceAll(id.String(), "-", "")[:8]
}

func canonical(method, path, ts, nonce, subject, service, admin string, body []byte) string {
	sum := sha256.Sum256(body)
	return strings.Join([]string{strings.ToUpper(method), path, ts, nonce, subject, service, admin,
		hex.EncodeToString(sum[:])}, "\n")
}

func (g *Gate) sign(method, path, ts, nonce, subject, admin string, body []byte) string {
	mac := hmac.New(sha256.New, g.cfg.Secret)
	mac.Write([]byte(canonical(method, path, ts, nonce, subject, g.cfg.ServiceID, admin, body)))
	return hex.EncodeToString(mac.Sum(nil))
}

// call performs one signed service request and returns the status and body.
func (g *Gate) call(ctx context.Context, method, path, subject string, body any) (int, []byte, error) {
	raw, err := json.Marshal(body)
	if err != nil {
		return 0, nil, err
	}
	ts := time.Now().UTC().Format(time.RFC3339)
	nonce := uuid.NewString()
	req, err := http.NewRequestWithContext(ctx, method, g.cfg.BaseURL+path, bytes.NewReader(raw))
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Lab-Service", g.cfg.ServiceID)
	req.Header.Set("X-Lab-Subject", subject)
	req.Header.Set("X-Lab-Timestamp", ts)
	req.Header.Set("X-Lab-Nonce", nonce)
	req.Header.Set("X-Lab-Signature", g.sign(method, path, ts, nonce, subject, "0", raw))
	client := &http.Client{Timeout: g.cfg.Timeout}
	resp, err := client.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	out, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	return resp.StatusCode, out, nil
}

// apiError mirrors the service's error body.
type apiError struct {
	Code    string         `json:"code"`
	Message string         `json:"message"`
	Details map[string]any `json:"details"`
}

var statusByCode = map[string]int{
	"UNAUTHENTICATED":      http.StatusUnauthorized,
	"ACCESS_DENIED":        http.StatusForbidden,
	"NOT_FOUND":            http.StatusNotFound,
	"VALIDATION_FAILED":    http.StatusBadRequest,
	"CONFLICT":             http.StatusConflict,
	"IDEMPOTENCY_MISMATCH": http.StatusConflict,
	"APPROVAL_REQUIRED":    http.StatusUnprocessableEntity,
	"QUOTA_EXCEEDED":       http.StatusConflict,
	"HOME_NOT_READY":       http.StatusUnprocessableEntity,
	"GRANT_EXPIRED":        http.StatusConflict,
	"GRANT_REVOKED":        http.StatusConflict,
	"NO_CAPACITY":          http.StatusUnprocessableEntity,
}

func toBuildError(status int, body []byte) error {
	var ae apiError
	if err := json.Unmarshal(body, &ae); err != nil || ae.Code == "" {
		return wsbuilder.BuildError{
			Status:  http.StatusServiceUnavailable,
			Message: "The lab policy service returned an unusable response.",
			Err:     fmt.Errorf("%s", strings.TrimSpace(string(body))),
		}
	}
	code, ok := statusByCode[ae.Code]
	if !ok {
		code = status
	}
	if code == 0 {
		code = http.StatusServiceUnavailable
	}
	detail := ae.Message
	if len(ae.Details) > 0 {
		if b, err := json.Marshal(ae.Details); err == nil {
			detail += " " + string(b)
		}
	}
	return wsbuilder.BuildError{
		Status:  code,
		Message: ae.Message,
		Err:     fmt.Errorf("lab policy: %s: %s", ae.Code, detail),
	}
}

// Admit reserves capacity for one build intent.
func (g *Gate) Admit(ctx context.Context, store database.Store, ws database.Workspace,
	trans database.WorkspaceTransition, intentID uuid.UUID,
	params []database.WorkspaceBuildParameter) error {
	if g == nil {
		return nil
	}
	spec, err := SpecFromParameters(params)
	if err != nil {
		return wsbuilder.BuildError{Status: http.StatusBadRequest,
			Message: "The workspace template parameters are not valid for the lab platform.", Err: err}
	}
	pool := PoolFor(spec)
	body := map[string]any{
		"subject_id": ws.OwnerID, "workspace_id": ws.ID, "workspace_name": ws.Name,
		"transition": string(trans), "template_id": ws.TemplateID,
		"template_version_id": ws.TemplateVersionID,
		"pool":                pool, "spec": spec, "build_intent_id": intentID,
	}
	status, out, err := g.call(ctx, http.MethodPost, "/api/v2/lab/platform/internal/v1/admission/workspace-build",
		ws.OwnerID.String(), body)
	if err != nil {
		// Fail closed: without a policy decision a managed workspace must not start.
		return wsbuilder.BuildError{Status: http.StatusServiceUnavailable,
			Message: "The lab policy service is unavailable; the workspace was not started.", Err: err}
	}
	if status != http.StatusOK {
		return toBuildError(status, out)
	}
	var dec admissionDecision
	if err := json.Unmarshal(out, &dec); err == nil && dec.Reservation.ID != uuid.Nil {
		g.reservations.Store(intentID, dec.Reservation.ID)
	}
	return nil
}

type admissionDecision struct {
	Reservation struct {
		ID uuid.UUID `json:"id"`
	} `json:"reservation"`
}

// Complete finalises one build. A stop or delete returns the committed
// capacity; a start or update promotes the reservation and records the
// trusted binding. It runs after the build transaction commits.
func (g *Gate) Complete(ctx context.Context, ws database.Workspace, build database.WorkspaceBuild,
	intentID uuid.UUID, params []database.WorkspaceBuildParameter) {
	if g == nil {
		return
	}
	if build.Transition == database.WorkspaceTransitionStop ||
		build.Transition == database.WorkspaceTransitionDelete {
		_, _, _ = g.call(ctx, http.MethodPost,
			"/api/v2/lab/platform/internal/v1/workspaces/"+ws.ID.String()+"/released",
			ws.OwnerID.String(), map[string]any{"reason": "reclaimed"})
		g.reservations.Delete(intentID)
		return
	}
	v, ok := g.reservations.Load(intentID)
	if !ok {
		return
	}
	resID, _ := v.(uuid.UUID)
	if resID == uuid.Nil {
		return
	}
	spec, err := SpecFromParameters(params)
	if err != nil {
		return
	}
	status, _, err := g.call(ctx, http.MethodPost,
		"/api/v2/lab/platform/internal/v1/reservations/"+resID.String()+"/commit",
		ws.OwnerID.String(), map[string]any{"build_id": build.ID, "workspace_id": ws.ID})
	if err != nil || status != http.StatusOK {
		return
	}
	g.reservations.Delete(intentID)
	g.registerBinding(ctx, ws, build, spec, resID)
}

// registerBinding records the immutable workspace link. It is best effort: a
// failure is reported by reconciliation, not by breaking a started workspace.
func (g *Gate) registerBinding(ctx context.Context, ws database.Workspace,
	build database.WorkspaceBuild, spec Spec, reservationID uuid.UUID) {
	body := map[string]any{
		"workspace_id": ws.ID, "workspace_name": ws.Name, "coder_user_id": ws.OwnerID,
		"template_id": ws.TemplateID, "template_version_id": build.TemplateVersionID,
		"namespace": NamespaceFor(ws.OwnerID), "pool": PoolFor(spec), "spec": spec,
		"reservation_id": reservationID, "build_id": build.ID,
	}
	_, _, _ = g.call(ctx, http.MethodPost, "/api/v2/lab/platform/internal/v1/bindings",
		ws.OwnerID.String(), body)
}

// Abandon releases a reservation after a failed build.
func (g *Gate) Abandon(ctx context.Context, ws database.Workspace, intentID uuid.UUID) {
	if g == nil {
		return
	}
	v, ok := g.reservations.Load(intentID)
	if !ok {
		return
	}
	resID, _ := v.(uuid.UUID)
	if resID == uuid.Nil {
		return
	}
	_, _, _ = g.call(ctx, http.MethodPost,
		"/api/v2/lab/platform/internal/v1/reservations/"+resID.String()+"/release",
		ws.OwnerID.String(), map[string]any{"reason": "build_failed"})
	g.reservations.Delete(intentID)
}

// Authorizer is the subset of coderd.API the proxy needs.
type Authorizer interface {
	Authorize(r *http.Request, action policy.Action, object rbac.Objecter) bool
}

// Handler proxies the platform API on the Coder origin. The subject and the
// administrator flag come from Coder's own middleware, never from the browser.
func Handler(a Authorizer, g *Gate) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		apiKey := httpmw.APIKey(r)
		if apiKey.UserID == uuid.Nil {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}
		admin := "0"
		if a.Authorize(r, policy.ActionUpdate, rbac.ResourceDeploymentConfig) {
			admin = "1"
		}
		body, err := io.ReadAll(io.LimitReader(r.Body, 4<<20))
		if err != nil {
			http.Error(w, "bad request", http.StatusBadRequest)
			return
		}
		_ = r.Body.Close()
		path := r.URL.Path
		ts := time.Now().UTC().Format(time.RFC3339)
		nonce := uuid.NewString()
		subject := apiKey.UserID.String()
		req, err := http.NewRequestWithContext(r.Context(), r.Method, g.cfg.BaseURL+path, bytes.NewReader(body))
		if err != nil {
			http.Error(w, "bad request", http.StatusBadRequest)
			return
		}
		for k, vs := range r.Header {
			if strings.HasPrefix(strings.ToLower(k), "x-lab-") {
				continue // never forward browser-supplied identity
			}
			for _, v := range vs {
				req.Header.Add(k, v)
			}
		}
		req.Header.Set("X-Lab-Service", g.cfg.ServiceID)
		req.Header.Set("X-Lab-Subject", subject)
		req.Header.Set("X-Lab-Admin", admin)
		req.Header.Set("X-Lab-Timestamp", ts)
		req.Header.Set("X-Lab-Nonce", nonce)
		req.Header.Set("X-Lab-Signature", g.sign(r.Method, path, ts, nonce, subject, admin, body))
		resp, err := (&http.Client{Timeout: 10 * time.Second}).Do(req)
		if err != nil {
			http.Error(w, "policy service unavailable", http.StatusServiceUnavailable)
			return
		}
		defer resp.Body.Close()
		for k, vs := range resp.Header {
			for _, v := range vs {
				w.Header().Add(k, v)
			}
		}
		w.WriteHeader(resp.StatusCode)
		_, _ = io.Copy(w, resp.Body)
	})
}
