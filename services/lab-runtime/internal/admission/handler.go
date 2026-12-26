package admission

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"sort"
	"strings"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

// Handler is the validating admission webhook.
type Handler struct {
	TrainingOwners  []string
	ManagedStudents bool
	HomeGraceOwners []string
	TrainingPolicy  *policy.Client
	Client          *kube.Client
	Decisions       decision.Provider
	Timeout         time.Duration
	NamespaceTTL    time.Duration
	Logger          *slog.Logger
	Now             func() time.Time

	// Namespace and ServiceAccount identify the webhook itself.
	Namespace      string
	ServiceAccount string
	// Provisioner is the Coder provisioning identity.
	ProvisionerNamespace      string
	ProvisionerServiceAccount string
	// HomeInitImage is the only image allowed for the controlled Home init Pod.
	HomeInitImage string
	// ExchangePublisherNamespace/ServiceAccount identify the controlled W1
	// initialization identity (PVC and bootstrap Pod), never DAV.
	ExchangePublisherNamespace      string
	ExchangePublisherServiceAccount string
	// ExchangeDAVPublisherNamespace/ServiceAccount identify the separate W4
	// DAV publishing identity. Empty or equal to the bootstrap identity denies
	// DAV publishing.
	ExchangeDAVPublisherNamespace      string
	ExchangeDAVPublisherServiceAccount string
	// ExchangeBootstrapImage and ExchangeDAVImage are the only images allowed
	// for the controlled bootstrap Pod and DAV Deployment. Empty keeps the
	// legacy unit-test path narrow but is not a production configuration.
	ExchangeBootstrapImage string
	ExchangeDAVImage       string
	// LonghornProvisionerNamespace/ServiceAccount identify the exact dynamic
	// provisioner allowed to create/update exchange PVs. Empty uses the known
	// longhorn-csi-service-account. The manager has only the separate scheduling report path.
	ExchangeProvisionerNamespace      string
	ExchangeProvisionerServiceAccount string

	// AllowHumanAdmins lets system:masters debug workloads, still validated.
	AllowHumanAdmins bool

	mu      sync.Mutex
	cache   map[string]namespaceEntry
	allowed int64
	denied  map[string]int64
	failed  int64
}

// Stats is a snapshot of webhook counters.
type Stats struct {
	Allowed int64            `json:"allowed"`
	Denied  map[string]int64 `json:"denied"`
	Failed  int64            `json:"failed"`
}

// Metrics renders the admission counters in Prometheus text format so the
// platform can alert on a fail-closed storm or an unavailable backend.
func (h *Handler) Metrics() string {
	stats := h.Stats()
	var b strings.Builder
	b.WriteString("# TYPE lab_runtime_admission_decisions_total counter\n")
	fmt.Fprintf(&b, "lab_runtime_admission_decisions_total{decision=\"allow\"} %d\n", stats.Allowed)
	codes := make([]string, 0, len(stats.Denied))
	for code := range stats.Denied {
		codes = append(codes, code)
	}
	sort.Strings(codes)
	for _, code := range codes {
		fmt.Fprintf(&b, "lab_runtime_admission_decisions_total{decision=\"deny\",code=%q} %d\n", code, stats.Denied[code])
	}
	b.WriteString("# TYPE lab_runtime_admission_backend_failures_total counter\n")
	fmt.Fprintf(&b, "lab_runtime_admission_backend_failures_total %d\n", stats.Failed)
	return b.String()
}

func (h *Handler) Stats() Stats {
	h.mu.Lock()
	defer h.mu.Unlock()
	out := Stats{Allowed: h.allowed, Failed: h.failed, Denied: map[string]int64{}}
	for k, v := range h.denied {
		out.Denied[k] = v
	}
	return out
}

// Review routes each request once. Subresources, volume control, training and
// garbage collection each own their identity checks. Do not send them to
// ordinary workspace authorization or charge them against an interactive grant.
func (h *Handler) Review(ctx context.Context, req *admissionRequest) *admissionResponse {
	resp := &admissionResponse{UID: req.UID, Allowed: true}

	if req.SubResource != "" {
		return h.reviewSubResource(req, resp)
	}
	if req.Kind.Kind == "PersistentVolumeClaim" || req.Kind.Kind == "PersistentVolume" {
		return h.reviewExchangeVolume(ctx, req, resp)
	}
	if !workloadKinds[req.Kind.Kind] {
		// The webhook is scoped to workload kinds; anything else is not ours.
		return resp
	}
	info, managed, err := h.namespaceInfo(ctx, req.Namespace)
	if err != nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "cannot verify the workspace namespace: "+err.Error())
	}
	if !managed {
		return resp
	}
	if reply := h.trainingReview(ctx, req, resp, info); reply != nil {
		return reply
	}
	// Kubernetes foreground deletion is a metadata-only Update by the
	// garbage collector. This narrowly-scoped path precedes provider/quote
	// handling; every other update keeps the normal fail-closed rules.
	if req.Operation == "UPDATE" && isGCUpdateTarget(req) {
		return h.reviewGCUpdate(req, resp)
	}
	if info.Suspended {
		return h.deny(resp, decision.CodeAccessDenied, "this account is suspended")
	}
	caller, warnings, err := h.classify(req.UserInfo)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}
	resp.Warnings = append(resp.Warnings, warnings...)

	if req.Kind.Kind == "Pod" && req.Operation == "DELETE" {
		return h.reviewExchangePodDelete(ctx, req, resp)
	}
	workload, err := parseObject(req)
	if err != nil {
		return h.deny(resp, decision.CodeSecurityRule, err.Error())
	}
	workload.Namespace = req.Namespace
	if workload.Name == homegrace.Name || workload.PodLabels[homegrace.Label] != "" || req.Name == homegrace.Name {
		return h.reviewHomeGrace(ctx, req, resp, info, caller)
	}
	if workload.Name == "" {
		return h.deny(resp, decision.CodeSecurityRule, "workload must have a stable name; generateName-only creation is not reviewable")
	}
	if outcome := h.reviewStorageWorkload(ctx, req, resp, workload, info, caller); outcome != nil {
		return outcome
	}
	return h.reviewWorkspace(ctx, req, resp, workload, info, caller)
}

func (h *Handler) denyViolations(resp *admissionResponse, violations []Violation) *admissionResponse {
	sorted := SortedViolations(violations)
	limit := len(sorted)
	if limit > 3 {
		limit = 3
	}
	messages := make([]string, 0, limit)
	for _, v := range sorted[:limit] {
		messages = append(messages, v.String())
	}
	h.mu.Lock()
	if h.denied == nil {
		h.denied = map[string]int64{}
	}
	h.denied[sorted[0].Rule]++
	h.mu.Unlock()
	resp.Allowed = false
	resp.Status = &status{
		Code:    http.StatusForbidden,
		Reason:  "Forbidden",
		Message: fmt.Sprintf("%s: %s", decision.CodeSecurityRule, strings.Join(messages, "; ")),
	}
	if resp.AuditAnnotations == nil {
		resp.AuditAnnotations = map[string]string{}
	}
	resp.AuditAnnotations["lab.example/rule"] = sorted[0].Rule
	return resp
}

func (h *Handler) deny(resp *admissionResponse, code, message string) *admissionResponse {
	if message == "" {
		message = "denied by lab runtime policy"
	}
	resp.Allowed = false
	resp.Status = &status{
		Code:    http.StatusForbidden,
		Reason:  "Forbidden",
		Message: fmt.Sprintf("%s: %s", code, message),
	}
	h.mu.Lock()
	if h.denied == nil {
		h.denied = map[string]int64{}
	}
	h.denied[code]++
	if code == decision.CodePolicyUnavailable {
		h.failed++
	}
	h.mu.Unlock()
	return resp
}

func (h *Handler) log() *slog.Logger {
	if h.Logger != nil {
		return h.Logger
	}
	return slog.Default()
}

func parseObject(req *admissionRequest) (*Workload, error) {
	if len(req.Object) == 0 {
		return nil, errors.New("admission request has no object")
	}
	obj := map[string]any{}
	if err := json.Unmarshal(req.Object, &obj); err != nil {
		return nil, fmt.Errorf("decode object: %w", err)
	}
	return Parse(req.Kind.Kind, obj)
}

// Ready reports whether the webhook can serve traffic.
//
// It deliberately does not call the policy backend: a readiness probe must not
// create audit records or consume a decision. Backend failure surfaces as a
// fail-closed denial on real requests, and the denial counters plus the
// POLICY_UNAVAILABLE series are the alerting signal.
func (h *Handler) Ready(ctx context.Context) error {
	if h.Decisions == nil {
		return errors.New("no policy backend configured")
	}
	if _, err := h.Client.ServerVersion(ctx); err != nil {
		return fmt.Errorf("kubernetes api: %w", err)
	}
	return nil
}

func containsString(value any, want string) bool {
	items, _ := value.([]any)
	for _, item := range items {
		if text, ok := item.(string); ok && text == want {
			return true
		}
	}
	return false
}
