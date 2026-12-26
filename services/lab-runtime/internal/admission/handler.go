package admission

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"reflect"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const maxBodyBytes = 4 << 20

var uuidPattern = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)

// controllerAccounts are the only workload controllers allowed to create
// objects in a workspace namespace.
var controllerAccounts = map[string]string{
	"deployment-controller":  "ReplicaSet",
	"replicaset-controller":  "Pod",
	"statefulset-controller": "Pod",
	"job-controller":         "Pod",
	"daemonset-controller":   "Pod",
}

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
	// longhorn-csi-service-account; other longhorn-system accounts are denied.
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

type namespaceEntry struct {
	info    namespaceInfo
	managed bool
	expires time.Time
}

type namespaceInfo struct {
	ManagedTraining      bool
	Owner                string
	Tier                 string
	HomeClaim            string
	HomeReady            bool
	ScratchClass         string
	Suspended            bool
	ProjectViewID        string
	ProjectHandle        string
	ProjectUID           int64
	ExchangeStorageID    string
	ExchangeClaim        string
	ExchangePhase        string
	ExchangeGeneration   int64
	ExchangeUID          int64
	ExchangePVCUID       string
	ExchangeVolumeHandle string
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

// --- admission API types -------------------------------------------------

type reviewRequest struct {
	APIVersion string            `json:"apiVersion"`
	Kind       string            `json:"kind"`
	Request    *admissionRequest `json:"request"`
}

type admissionRequest struct {
	UID         string               `json:"uid"`
	Kind        groupVersionKind     `json:"kind"`
	Resource    groupVersionResource `json:"resource"`
	SubResource string               `json:"subResource"`
	Name        string               `json:"name"`
	Namespace   string               `json:"namespace"`
	Operation   string               `json:"operation"`
	UserInfo    userInfo             `json:"userInfo"`
	Object      json.RawMessage      `json:"object"`
	OldObject   json.RawMessage      `json:"oldObject"`
	DryRun      *bool                `json:"dryRun"`
}

type groupVersionKind struct {
	Group   string `json:"group"`
	Version string `json:"version"`
	Kind    string `json:"kind"`
}

type groupVersionResource struct {
	Group    string `json:"group"`
	Version  string `json:"version"`
	Resource string `json:"resource"`
}

type userInfo struct {
	Username string              `json:"username"`
	UID      string              `json:"uid"`
	Groups   []string            `json:"groups"`
	Extra    map[string][]string `json:"extra"`
}

type reviewResponse struct {
	APIVersion string            `json:"apiVersion"`
	Kind       string            `json:"kind"`
	Response   admissionResponse `json:"response"`
}

type admissionResponse struct {
	UID              string            `json:"uid"`
	Allowed          bool              `json:"allowed"`
	Status           *status           `json:"status,omitempty"`
	Warnings         []string          `json:"warnings,omitempty"`
	AuditAnnotations map[string]string `json:"auditAnnotations,omitempty"`
	PatchType        *string           `json:"patchType,omitempty"`
}

type status struct {
	Code    int32  `json:"code,omitempty"`
	Message string `json:"message,omitempty"`
	Reason  string `json:"reason,omitempty"`
}

// --- HTTP ---------------------------------------------------------------

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	switch r.URL.Path {
	case "/validate":
	case "/healthz":
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok"))
		return
	case "/readyz":
		ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
		defer cancel()
		if _, err := h.Client.ServerVersion(ctx); err != nil {
			http.Error(w, "kubernetes api unreachable", http.StatusServiceUnavailable)
			return
		}
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok"))
		return
	case "/stats":
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(h.Stats())
		return
	case "/metrics":
		w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
		_, _ = w.Write([]byte(h.Metrics()))
		return
	default:
		http.NotFound(w, r)
		return
	}
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	body, err := io.ReadAll(io.LimitReader(r.Body, maxBodyBytes))
	if err != nil {
		http.Error(w, "read body", http.StatusBadRequest)
		return
	}
	var review reviewRequest
	if err := json.Unmarshal(body, &review); err != nil {
		http.Error(w, "decode AdmissionReview", http.StatusBadRequest)
		return
	}
	if review.APIVersion != "admission.k8s.io/v1" || review.Request == nil {
		http.Error(w, "expected an admission.k8s.io/v1 AdmissionReview request", http.StatusBadRequest)
		return
	}
	ctx := r.Context()
	if h.Timeout > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, h.Timeout)
		defer cancel()
	}
	resp := h.Review(ctx, review.Request)
	out := reviewResponse{APIVersion: "admission.k8s.io/v1", Kind: "AdmissionReview", Response: *resp}
	w.Header().Set("Content-Type", "application/json")
	if err := json.NewEncoder(w).Encode(out); err != nil {
		h.log().Error("write admission response", "error", err)
	}
}

// instance is the round-four instance identity carried on a managed pod.
type instance struct {
	BuildID       string
	ReservationID string
	SpecRevision  int64
}

// instanceFromLabels requires the protected labels. Without them the object
// cannot be tied to the reservation that admitted it, so it is refused rather
// than validated against "whatever is currently live".
func instanceFromLabels(labels map[string]string) (instance, error) {
	buildID := labels["lab.example/build-id"]
	reservationID := labels["lab.example/reservation-id"]
	revisionRaw := labels["lab.example/spec-revision"]
	if buildID == "" || reservationID == "" || revisionRaw == "" {
		return instance{}, fmt.Errorf("the workload is missing the trusted instance labels (build-id, reservation-id, spec-revision)")
	}
	if !uuidPattern.MatchString(buildID) || !uuidPattern.MatchString(reservationID) {
		return instance{}, fmt.Errorf("the workload instance labels are not canonical UUIDs")
	}
	revision, err := strconv.ParseInt(revisionRaw, 10, 64)
	if err != nil || revision < 1 {
		return instance{}, fmt.Errorf("spec-revision %q is not a positive integer", revisionRaw)
	}
	return instance{BuildID: buildID, ReservationID: reservationID, SpecRevision: revision}, nil
}

// --- decision logic -----------------------------------------------------

// Review decides one admission request. It never mutates policy state.

// nodeNameUpdateAllowed reports whether an UPDATE merely keeps the placement the
// scheduler already recorded. The old object must carry the same trusted owner
// and workspace labels, so a forged old object cannot unlock placement.
func nodeNameUpdateAllowed(req *admissionRequest, w *Workload, owner, workspaceID string) bool {
	if req.Operation != "UPDATE" || w.PodSpec.NodeName == "" || len(req.OldObject) == 0 {
		return false
	}
	old, err := parseObject(&admissionRequest{Kind: req.Kind, Object: req.OldObject, Namespace: req.Namespace, Operation: req.Operation})
	if err != nil {
		return false
	}
	if old.PodSpec.NodeName != w.PodSpec.NodeName {
		return false
	}
	return w.PodLabels[project.OwnerIDLabel] == owner &&
		w.PodLabels[project.WorkspaceIDLabel] == workspaceID &&
		old.PodLabels[project.OwnerIDLabel] == owner &&
		old.PodLabels[project.WorkspaceIDLabel] == workspaceID
}

// revokedBindingUpdate recognizes a trusted binder/Coder metadata UPDATE of an
// existing workspace that still mounts the same exchange claim in the revoked
// phase. It is allowed only when both old and new objects pass the normal
// ready mount/UID/generation-shape checks for the Pod's recorded generation;
// this keeps stop/scale and cleanup possible without allowing a new mount.
func revokedBindingUpdate(req *admissionRequest, w *Workload, c decision.Constraints) bool {
	if req.Operation != "UPDATE" || c.Exchange == nil || c.Exchange.Phase != "revoked" || len(req.OldObject) == 0 {
		return false
	}
	old, err := parseObject(&admissionRequest{Kind: req.Kind, Object: req.OldObject, Namespace: req.Namespace, Operation: req.Operation})
	if err != nil {
		return false
	}
	if w.PodLabels[project.DAVAppLabel] == project.DAVAppValue || old.PodLabels[project.DAVAppLabel] == project.DAVAppValue ||
		w.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue || old.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue {
		return false
	}
	generationRaw, oldGeneration := w.PodLabels[project.ExchangeGenerationLabel], old.PodLabels[project.ExchangeGenerationLabel]
	if generationRaw == "" || generationRaw != oldGeneration {
		return false
	}
	generation, err := strconv.ParseInt(generationRaw, 10, 64)
	if err != nil || generation < 1 {
		return false
	}
	allow := c
	ex := *c.Exchange
	ex.Phase = "ready"
	ex.Generation = generation
	allow.Exchange = &ex
	return len(exchangeViolations(w, allow)) == 0 && len(exchangeViolations(old, allow)) == 0
}

// staticViolationsForRequest drops only the nodeName violation that a legal
// scheduler-preserving UPDATE would otherwise trip, and the revoked-phase
// mount error for an existing workspace stop/scale update that preserves the
// exact exchange mount and passes the same shape checks as a ready mount.
func staticViolationsForRequest(req *admissionRequest, w *Workload, c decision.Constraints, owner, workspaceID string) []Violation {
	violations := StaticViolations(w, c)
	if revokedBindingUpdate(req, w, c) {
		kept := violations[:0]
		for _, v := range violations {
			if v.Rule == RuleVolumeClaim && v.Field == "spec.volumes" && strings.Contains(v.Message, "is not ready for mounting") {
				continue
			}
			kept = append(kept, v)
		}
		violations = kept
	}
	if !nodeNameUpdateAllowed(req, w, owner, workspaceID) {
		return violations
	}
	kept := violations[:0]
	for _, v := range violations {
		if v.Rule == RuleNodeName && v.Field == "spec.nodeName" {
			continue
		}
		kept = append(kept, v)
	}
	return kept
}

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
		if req.Operation != "CREATE" || caller != "runtime" || h.Namespace == "" || h.ServiceAccount == "" ||
			req.Kind.Kind != "Pod" || req.Kind.Group != "" || req.Kind.Version != "v1" ||
			req.Resource.Group != "" || req.Resource.Version != "v1" || req.Resource.Resource != "pods" ||
			(req.Name != "" && req.Name != homegrace.Name) || !slices.Contains(h.HomeGraceOwners, info.Owner) ||
			!info.HomeReady || info.HomeClaim != policy.HomeClaimFor(info.Owner) {
			return h.deny(resp, decision.CodeAccessDenied, "only Runtime may create an enabled home grace Pod")
		}
		raw, _ := decodeAdmissionObject(req.Object)
		binding, ok := homegrace.Match(raw, info.Owner, false)
		if !ok || (binding.TaskID() != "" && !slices.Contains(h.TrainingOwners, info.Owner)) ||
			binding.Check(ctx, h.Client, h.TrainingPolicy) != nil {
			return h.deny(resp, decision.CodeSecurityRule, "home grace requires the exact Pod, live workload, and bound personal volume")
		}
		return resp
	}
	if workload.Name == "" {
		return h.deny(resp, decision.CodeSecurityRule, "workload must have a stable name; generateName-only creation is not reviewable")
	}

	// Exchange publisher identities are not ordinary workspace callers. They
	// may enter only their own controlled path; do this before binding,
	// home-init, or any Policy decision so an ordinary workload can never be
	// laundered through the normal workspace path.
	switch caller {
	case "exchange-publisher":
		if workload.Kind == "Pod" && workload.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue {
			return h.reviewExchangeBootstrap(ctx, req, resp, workload, info, caller)
		}
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap publisher may only submit the controlled bootstrap Pod")
	case "exchange-dav-publisher":
		if workload.Kind == "Deployment" && workload.PodLabels[project.DAVAppLabel] == project.DAVAppValue {
			return h.reviewExchangeDAV(ctx, req, resp, workload, info, caller)
		}
		return h.deny(resp, decision.CodeAccessDenied, "DAV publisher may only submit the controlled DAV Deployment")
	}

	if workload.PodLabels[project.DAVAppLabel] == project.DAVAppValue {
		return h.reviewExchangeDAV(ctx, req, resp, workload, info, caller)
	}
	if workload.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue {
		return h.reviewExchangeBootstrap(ctx, req, resp, workload, info, caller)
	}
	if workload.PodLabels["lab.example/home-init"] == "true" {
		return h.reviewHomeInit(ctx, req, resp, workload, info, caller)
	}
	workspaceID, err := h.verifyBinding(ctx, workload, info, caller)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}
	instance, err := instanceFromLabels(workload.PodLabels)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}

	// Cheap, backend-independent security screening first.
	if violations := staticViolationsForRequest(req, workload, decision.Constraints{PreSecurity: true}, info.Owner, workspaceID); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}

	// Then the dynamic entitlement check. Failure to obtain a verdict is a
	// denial: the managed path is fail-closed.
	totals, _, err := workload.Totals()
	if err != nil {
		return h.deny(resp, decision.CodeSecurityRule, err.Error())
	}
	pool, gpuModel := requestedPool(workload.PodSpec.NodeSelector)
	if pool == "" && totals.GPUCount() == 0 {
		// CPU workspaces share the GPU workers without a GPU pool selector.
		pool = PoolCPU
	}
	request := decision.Request{
		UID:              req.UID,
		Operation:        req.Operation,
		Kind:             req.Kind.Kind,
		Name:             workload.Name,
		Pool:             pool,
		CPU:              totals.RequestMilliCPU,
		Memory:           totals.RequestMemory,
		EphemeralStorage: 0,
		GPU:              totals.GPUCount(),
		GPUModel:         gpuModel,
		Containers:       len(workload.PodSpec.Containers),
		InitContainers:   len(workload.PodSpec.InitContainers),
		PodLabels:        workload.PodLabels,
	}
	var verdict decision.Decision
	if h.Decisions == nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "no policy backend is configured")
	}
	verdict, err = h.Decisions.Decide(ctx, decision.Subject{
		UserID:        info.Owner,
		Namespace:     req.Namespace,
		WorkspaceID:   workspaceID,
		BuildID:       instance.BuildID,
		ReservationID: instance.ReservationID,
		SpecRevision:  instance.SpecRevision,
	}, request)
	if err != nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "policy backend unavailable: "+err.Error())
	}
	if !verdict.Allow {
		code := verdict.Code
		if code == "" {
			code = decision.CodeAccessDenied
		}
		return h.deny(resp, code, verdict.Reason)
	}

	// Re-run the rules with the backend's constraints so claims, storage
	// classes, GPU models and pod budgets are checked against real records.
	if violations := staticViolationsForRequest(req, workload, verdict.Constraints, info.Owner, workspaceID); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}

	resp.AuditAnnotations = map[string]string{
		"lab.example/owner-id":     info.Owner,
		"lab.example/workspace-id": workspaceID,
		"lab.example/pool":         pool,
	}
	if verdict.DecisionID != "" {
		resp.AuditAnnotations["lab.example/decision-id"] = verdict.DecisionID
	}
	h.mu.Lock()
	h.allowed++
	h.mu.Unlock()
	return resp
}

const gcUsername = "system:serviceaccount:kube-system:generic-garbage-collector"

func isGCUpdateTarget(req *admissionRequest) bool {
	if req.Operation != "UPDATE" || req.UserInfo.Username != gcUsername ||
		req.Kind.Group != "apps" || req.Kind.Version != "v1" {
		return false
	}
	return req.Kind.Kind == "Deployment" || req.Kind.Kind == "ReplicaSet"
}

// Only the GC may finish a deletion. Normal foreground deletion and
// idle DAV history both require the same full-object equality below.
func (h *Handler) reviewGCUpdate(req *admissionRequest, resp *admissionResponse) *admissionResponse {
	if len(req.OldObject) == 0 {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has no old object")
	}
	var oldObj, newObj map[string]any
	if err := json.Unmarshal(req.OldObject, &oldObj); err != nil {
		return h.deny(resp, decision.CodeSecurityRule, "old object is not valid JSON")
	}
	if len(req.Object) == 0 {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has no object")
	}
	if err := json.Unmarshal(req.Object, &newObj); err != nil {
		return h.deny(resp, decision.CodeSecurityRule, "object is not valid JSON")
	}
	oldMeta, _ := oldObj["metadata"].(map[string]any)
	newMeta, _ := newObj["metadata"].(map[string]any)
	if oldMeta == nil || newMeta == nil {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection object has no metadata")
	}
	if oldMeta["deletionTimestamp"] == nil || newMeta["deletionTimestamp"] == nil ||
		!reflect.DeepEqual(oldMeta["deletionTimestamp"], newMeta["deletionTimestamp"]) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update requires a deleting object")
	}
	if !reflect.DeepEqual(oldMeta["uid"], newMeta["uid"]) ||
		!reflect.DeepEqual(oldMeta["name"], newMeta["name"]) ||
		!reflect.DeepEqual(oldMeta["namespace"], newMeta["namespace"]) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update changed object identity")
	}
	oldFinalizers, okOld := oldMeta["finalizers"].([]any)
	newFinalizers, okNew := newMeta["finalizers"].([]any)
	if !okOld {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has no old finalizer array")
	}
	// The API may serialize an emptied finalizer list as [] or null.
	if !okNew {
		if newMeta["finalizers"] == nil {
			newFinalizers, okNew = []any{}, true
		} else {
			return h.deny(resp, decision.CodeSecurityRule, "garbage collection update has an invalid new finalizer array")
		}
	}
	target, audit := "foregroundDeletion", "lab.example/gc-foreground-deletion"
	if len(oldFinalizers) == 1 && oldFinalizers[0] == "orphan" && idleDAVHistory(req, oldObj) {
		target, audit = "orphan", "lab.example/gc-dav-history"
	}
	oldRest := make([]any, 0, len(oldFinalizers))
	removed := 0
	for _, f := range oldFinalizers {
		if f == target && removed == 0 {
			removed++
			continue
		}
		oldRest = append(oldRest, f)
	}
	if removed != 1 || !reflect.DeepEqual(oldRest, newFinalizers) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update must remove exactly one "+target+" finalizer")
	}
	// Ignore only transport metadata. Spec, status, ownerReferences, labels,
	// annotations, generation, protected fields and all other metadata remain
	// byte-for-byte equivalent in the normalized objects.
	oldNorm := cloneMap(oldObj)
	newNorm := cloneMap(newObj)
	for _, m := range []map[string]any{oldNorm["metadata"].(map[string]any), newNorm["metadata"].(map[string]any)} {
		delete(m, "finalizers")
		delete(m, "resourceVersion")
		delete(m, "managedFields")
	}
	if !reflect.DeepEqual(oldNorm, newNorm) {
		return h.deny(resp, decision.CodeSecurityRule, "garbage collection update changed protected object data")
	}
	resp.AuditAnnotations = map[string]string{audit: "allowed"}
	h.mu.Lock()
	h.allowed++
	h.mu.Unlock()
	return resp
}

func cloneMap(in map[string]any) map[string]any {
	raw, _ := json.Marshal(in)
	var out map[string]any
	_ = json.Unmarshal(raw, &out)
	return out
}

// reviewHomeInit is the narrow management path for the controlled Home
// initialization Pod. It never calls the user's CPU/GPU decision and cannot be
// used by an ordinary workspace or the shared provisioner.
func (h *Handler) reviewHomeInit(ctx context.Context, req *admissionRequest, resp *admissionResponse, w *Workload, info namespaceInfo, caller string) *admissionResponse {
	if caller != "runtime" {
		return h.deny(resp, decision.CodeAccessDenied, "Home initialization is reserved for the Runtime service identity")
	}
	labels := w.PodLabels
	owner, claim, pvcUID := labels[project.OwnerIDLabel], labels["lab.example/home-claim"], labels["lab.example/pvc-uid"]
	uidRaw, gidRaw := labels["lab.example/home-uid"], labels["lab.example/home-gid"]
	if owner != info.Owner || claim == "" || pvcUID == "" || uidRaw == "" || gidRaw == "" {
		return h.deny(resp, decision.CodeAccessDenied, "Home init labels are incomplete or cross-owner")
	}
	uid, gid := int64(0), int64(0)
	if _, err := fmt.Sscanf(uidRaw, "%d", &uid); err != nil || uid < 10000 {
		return h.deny(resp, decision.CodeAccessDenied, "Home init uid is not a registered platform id")
	}
	if _, err := fmt.Sscanf(gidRaw, "%d", &gid); err != nil || gid < 10000 {
		return h.deny(resp, decision.CodeAccessDenied, "Home init gid is not a registered platform id")
	}
	if h.HomeInitImage == "" || len(w.PodSpec.Containers) != 1 || w.PodSpec.Containers[0].Image != h.HomeInitImage {
		return h.deny(resp, decision.CodeSecurityRule, "Home init must use the configured fixed tool image")
	}
	if w.PodSpec.HostNetwork || w.PodSpec.HostPID || w.PodSpec.HostIPC || w.PodSpec.NodeName != "" {
		return h.deny(resp, decision.CodeSecurityRule, "Home init may not use host namespaces or a fixed node")
	}
	if len(w.PodSpec.InitContainers) > 0 || len(w.PodSpec.EphemeralContainers) > 0 {
		return h.deny(resp, decision.CodeSecurityRule, "Home init may not add init/ephemeral containers")
	}
	if len(w.PodSpec.Volumes) != 1 || mapOf(w.PodSpec.Volumes[0], "persistentVolumeClaim")["claimName"] != claim {
		return h.deny(resp, decision.CodeSecurityRule, "Home init may mount only the owner's Home claim")
	}
	pvc, found, err := h.Client.GetObject(ctx, project.PVClaimResource, req.Namespace, claim)
	if err != nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "cannot read the Home claim: "+err.Error())
	}
	if !found {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim does not exist")
	}
	meta, _ := pvc["metadata"].(map[string]any)
	if got, _ := meta["uid"].(string); got != pvcUID {
		return h.deny(resp, decision.CodeAccessDenied, "Home init pvc_uid is not the current claim instance")
	}
	if l, _ := meta["labels"].(map[string]any); l[project.OwnerIDLabel] != info.Owner {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim belongs to another owner")
	}
	spec := mapOf(pvc, "spec")
	if spec["storageClassName"] != "lab-home-longhorn" || !containsString(spec["accessModes"], "ReadWriteMany") {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim is not the Longhorn RWX class")
	}
	if phase := mapOf(pvc, "status")["phase"]; phase != "Bound" {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim is not Bound")
	}
	constraints := decision.Constraints{HomeClaim: claim, HomeUID: uid, HomeGID: gid}
	if violations := staticViolationsForRequest(req, w, constraints, info.Owner, ""); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}
	resp.AuditAnnotations = map[string]string{"lab.example/owner-id": info.Owner,
		"lab.example/home-init": "true", "lab.example/pvc-uid": pvcUID}
	return resp
}

func (h *Handler) reviewSubResource(req *admissionRequest, resp *admissionResponse) *admissionResponse {
	switch req.SubResource {
	case "binding":
		// Only the scheduler may bind a pod to a node; every other caller is
		// attempting to bypass scheduling.
		if req.UserInfo.Username == "system:kube-scheduler" {
			return resp
		}
		return h.deny(resp, decision.CodeSecurityRule, "pod binding is restricted to the scheduler")
	case "ephemeralcontainers":
		if _, _, err := h.classify(req.UserInfo); err == nil && h.AllowHumanAdmins {
			if hasGroup(req.UserInfo.Groups, "system:masters") {
				resp.Warnings = append(resp.Warnings, "ephemeral container injected by a human administrator")
				return resp
			}
		}
		return h.deny(resp, decision.CodeSecurityRule, "workspace pods do not accept debug containers")
	case "scale":
		// Scaling a workspace deployment would run two pods against one budget.
		// Coder never uses the scale subresource, so deny it outright.
		return h.deny(resp, decision.CodeSecurityRule, "workspace workloads may not be scaled through the scale subresource")
	case "status", "eviction", "attach", "exec", "portforward", "log", "proxy":
		return resp
	}
	return resp
}

func (h *Handler) verifyBinding(ctx context.Context, w *Workload, info namespaceInfo, caller string) (string, error) {
	workspaceID := w.PodLabels[project.WorkspaceIDLabel]
	if !uuidPattern.MatchString(workspaceID) {
		return "", fmt.Errorf("workspace binding label %s is missing or not a canonical workspace UUID", project.WorkspaceIDLabel)
	}
	if owner := w.PodLabels[project.OwnerIDLabel]; owner != "" && owner != info.Owner {
		return "", fmt.Errorf("workload claims owner %q but the namespace belongs to another account", owner)
	}
	// A shared provisioner ServiceAccount and a copyable label are not proof of
	// identity on their own: the object must also sit in the owner's namespace
	// and, for controller-created children, chain back to an admitted parent.
	if err := h.verifyOwnerChain(ctx, w, info.Owner); err != nil {
		return "", err
	}
	if caller == "controller" && len(w.OwnerRefs) == 0 {
		return "", fmt.Errorf("controller %q created an object without an ownerReference", w.Kind)
	}
	return workspaceID, nil
}

func (h *Handler) verifyOwnerChain(ctx context.Context, w *Workload, owner string) error {
	ref, ok := controllerRef(w.OwnerRefs)
	if !ok {
		if len(w.OwnerRefs) == 0 {
			return nil
		}
		return fmt.Errorf("ownerReferences do not name a controller")
	}
	switch ref.Kind {
	case "ReplicaSet":
		parent, found, err := h.Client.GetObject(ctx, project.ReplicaSetResource, w.Namespace, ref.Name)
		if err != nil {
			return fmt.Errorf("resolve owner %s/%s: %w", ref.Kind, ref.Name, err)
		}
		if !found {
			return fmt.Errorf("owner %s/%s not found", ref.Kind, ref.Name)
		}
		if err := checkLabel(parent, project.OwnerIDLabel, owner); err != nil {
			return err
		}
		return h.verifyTemplateOwner(ctx, parent, w)
	case "Deployment", "StatefulSet", "DaemonSet", "Job":
		resource := map[string]kube.Resource{
			"Deployment": project.DeploymentResource, "StatefulSet": project.StatefulSetResource,
			"DaemonSet": kube.GroupVersion("apps", "v1", "daemonsets"), "Job": project.JobResource,
		}[ref.Kind]
		parent, found, err := h.Client.GetObject(ctx, resource, w.Namespace, ref.Name)
		if err != nil {
			return fmt.Errorf("resolve owner %s/%s: %w", ref.Kind, ref.Name, err)
		}
		if !found {
			return fmt.Errorf("owner %s/%s not found", ref.Kind, ref.Name)
		}
		if err := checkLabel(parent, project.OwnerIDLabel, owner); err != nil {
			return err
		}
		return h.verifyTemplateOwner(ctx, parent, w)
	default:
		return fmt.Errorf("workloads may not be owned by a %q", ref.Kind)
	}
}

func (h *Handler) verifyTemplateOwner(_ context.Context, parent map[string]any, w *Workload) error {
	meta := mapOf(parent, "metadata")
	labels := stringMap(meta["labels"])
	if owner := labels[project.OwnerIDLabel]; owner != "" && owner != w.PodLabels[project.OwnerIDLabel] {
		return fmt.Errorf("parent owner %q does not match the pod owner", owner)
	}
	template := mapOf(mapOf(parent, "spec"), "template")
	parentLabels := stringMap(mapOf(template, "metadata")["labels"])
	if parentLabels[project.WorkspaceIDLabel] != w.PodLabels[project.WorkspaceIDLabel] {
		return fmt.Errorf("parent workload is bound to a different workspace")
	}
	return nil
}

func (h *Handler) classify(info userInfo) (string, []string, error) {
	username := info.Username
	if strings.HasPrefix(username, "system:serviceaccount:") {
		parts := strings.Split(strings.TrimPrefix(username, "system:serviceaccount:"), ":")
		if len(parts) != 2 {
			return "", nil, fmt.Errorf("unrecognised service account identity %q", username)
		}
		namespace, account := parts[0], parts[1]
		switch {
		case namespace == h.ProvisionerNamespace && account == h.ProvisionerServiceAccount:
			return "provisioner", nil, nil
		case namespace == h.Namespace && account == h.ServiceAccount:
			return "runtime", nil, nil
		case h.ExchangePublisherNamespace != "" && namespace == h.ExchangePublisherNamespace && account == h.ExchangePublisherServiceAccount:
			return "exchange-publisher", nil, nil
		case h.exchangeDAVPublisherConfigured() && namespace == h.ExchangeDAVPublisherNamespace && account == h.ExchangeDAVPublisherServiceAccount:
			return "exchange-dav-publisher", nil, nil
		case namespace == "kube-system" && controllerAccounts[account] != "":
			return "controller", nil, nil
		default:
			return "", nil, fmt.Errorf("service account %s/%s may not create workloads in a workspace namespace", namespace, account)
		}
	}
	if hasGroup(info.Groups, "system:masters") && h.AllowHumanAdmins {
		return "admin", []string{"workload created by a cluster administrator outside the Coder provisioning path"}, nil
	}
	return "", nil, fmt.Errorf("only the Coder provisioner may create workloads in a workspace namespace")
}

func (h *Handler) namespaceInfo(ctx context.Context, namespace string) (namespaceInfo, bool, error) {
	if namespace == "" {
		return namespaceInfo{}, false, nil
	}
	now := h.now()
	h.mu.Lock()
	if entry, ok := h.cache[namespace]; ok && now.Before(entry.expires) {
		h.mu.Unlock()
		return entry.info, entry.managed, nil
	}
	h.mu.Unlock()

	obj, found, err := h.Client.GetObject(ctx, project.NamespaceResource, "", namespace)
	if err != nil {
		return namespaceInfo{}, false, err
	}
	entry := namespaceEntry{expires: now.Add(h.ttl())}
	if !found {
		h.store(namespace, entry)
		return namespaceInfo{}, false, nil
	}
	labels := stringMap(mapOf(obj, "metadata")["labels"])
	entry.managed = labels[project.ManagedByLabel] == project.ManagedByValue
	if entry.managed {
		owner := labels[project.OwnerIDLabel]
		switch {
		case !uuidPattern.MatchString(owner):
			return namespaceInfo{}, false, fmt.Errorf("namespace %q carries an invalid owner label", namespace)
		case desired.Namespace(owner) != namespace:
			return namespaceInfo{}, false, fmt.Errorf("namespace %q does not belong to owner %q", namespace, owner)
		}
		annotations := stringMap(mapOf(obj, "metadata")["annotations"])
		generation, _ := strconv.ParseInt(annotations[project.ExchangeGenerationAnno], 10, 64)
		exchangeUID, _ := strconv.ParseInt(annotations[project.ExchangeUIDAnno], 10, 64)
		projectUID, _ := strconv.ParseInt(annotations[project.ProjectUIDAnno], 10, 64)
		entry.info = namespaceInfo{
			Owner:                owner,
			Tier:                 labels[project.OwnerTierLabel],
			HomeClaim:            annotations[project.HomeClaimAnno],
			HomeReady:            annotations[project.HomeReadyAnno] == "true",
			ManagedTraining:      annotations[project.TrainingAnno] == "true",
			ScratchClass:         annotations[project.ScratchClassAnno],
			Suspended:            labels[project.SuspendedLabel] == "true",
			ProjectViewID:        annotations[project.ProjectViewAnno],
			ProjectHandle:        annotations[project.ProjectHandleAnno],
			ProjectUID:           projectUID,
			ExchangeStorageID:    annotations[project.ExchangeStorageAnno],
			ExchangeClaim:        annotations[project.ExchangeClaimAnno],
			ExchangePhase:        annotations[project.ExchangePhaseAnno],
			ExchangeGeneration:   generation,
			ExchangeUID:          exchangeUID,
			ExchangePVCUID:       annotations[project.ExchangePVCUIDAnno],
			ExchangeVolumeHandle: annotations[project.ExchangeVolumeHandleAnno],
		}
	}
	h.store(namespace, entry)
	return entry.info, entry.managed, nil
}

func (h *Handler) store(namespace string, entry namespaceEntry) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.cache == nil {
		h.cache = map[string]namespaceEntry{}
	}
	if len(h.cache) > 4096 {
		h.cache = map[string]namespaceEntry{}
	}
	h.cache[namespace] = entry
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

func (h *Handler) ttl() time.Duration {
	if h.NamespaceTTL > 0 {
		return h.NamespaceTTL
	}
	return 10 * time.Second
}

func (h *Handler) now() time.Time {
	if h.Now != nil {
		return h.Now()
	}
	return time.Now()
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

func controllerRef(refs []OwnerRef) (OwnerRef, bool) {
	for _, ref := range refs {
		if ref.Controller != nil && *ref.Controller {
			return ref, true
		}
	}
	if len(refs) > 0 {
		return refs[0], true
	}
	return OwnerRef{}, false
}

func checkLabel(obj map[string]any, key, want string) error {
	labels := stringMap(mapOf(obj, "metadata")["labels"])
	if got := labels[key]; got != "" && got != want {
		return fmt.Errorf("parent object label %s=%q does not match the namespace owner", key, got)
	}
	return nil
}

func hasGroup(groups []string, want string) bool {
	for _, group := range groups {
		if group == want {
			return true
		}
	}
	return false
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
