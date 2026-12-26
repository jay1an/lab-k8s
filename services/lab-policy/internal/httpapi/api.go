// Package httpapi exposes the frozen v1 contract. Public routes are only
// reachable through the Coder policy bridge, which signs the verified subject;
// the service never trusts a user-supplied identity.
package httpapi

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"net/url"
	"strconv"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// ContractVersion is the OpenAPI version this build implements.
const ContractVersion = "1.3.0"

// Server wires the store and the envelope verifier to HTTP.
type Server struct {
	Store *store.PG
	// Coder validates user sessions and reads builds through the official API.
	Coder coder.Verifier
	// Tokens maps a service token to its role (runtime, storage, provisioner).
	Tokens map[string]string
	// CSRFKey signs the lab-only CSRF token bound to a verified session.
	CSRFKey []byte
	// AllowedOrigins is the same-origin allowlist for browser writes.
	AllowedOrigins []string
	// Candidate Coder coordinates, supplied by deployment configuration.
	CoderNamespace       string
	CoderService         string
	CoderServicePort     int
	ProvisionerNamespace string
	ProvisionerSA        string
	// Resources and Workspaces are injected providers; nil means not configured.
	Resources  ResourceSnapshotReader
	Workspaces WorkspaceAccessReader
	// CoderAccessURL is the configured public Coder origin (scheme, host, port).
	CoderAccessURL   *url.URL
	HomeBackupTarget string
	// ApprovedOfflineImages is an exact, server-owned allowlist of pre-cached
	// image references already verified on the compute nodes.
	ApprovedOfflineImages []string
	// PilotOwners limits the internal expiry discovery/verify endpoints to the
	// listed test identities. Empty keeps the existing unrestricted runtime path.
	PilotOwners []uuid.UUID
	// PublicVolumeClaims is a server-controlled owner->fixed public PVC list.
	// Default empty; user/template input never populates it.
	PublicVolumeClaims map[uuid.UUID][]string
	// CoderAppHostname is the separately configured app wildcard,
	// for example "*.apps.lab.internal". It is never derived from a response.
	CoderAppHostname string
	Logger           *slog.Logger
	ExchangeEnabled  bool
	TrainingOwners   map[uuid.UUID]bool
	// Gates new submissions only, so the previous release can drain cleanly.
	TrainingExchange bool
	TrainingHardware bool
	// Gates new students only. Existing enrollment records remain managed.
	StudentEnrollment bool
	StudentPilot      string
	Members           *members.Directory
	gpuRefresh        chan<- struct{}
	// WorkspaceImagesCatalog is the publish-stage-generated non-sensitive
	// catalog input for GET /workspace-images. Empty falls back to the trusted
	// Policy catalog plus public Coder parameters (no image addresses).
	WorkspaceImagesCatalog string
	// R57 personal images are default-disabled. W3 owns artifact content; W2
	// stores metadata and forwards bounded chunks/actions through this URL.
	PersonalImagesEnabled     bool
	PersonalImagePilotOwner   uuid.UUID
	PersonalImagePilotVersion uuid.UUID
	PersonalImagesW3URL       string
	PersonalImagesW3Token     string
	PersonalImagesRegistries  []string
	PersonalImagesMaxBytes    int64
	Now                       func() time.Time
}

type ctxKey int

const identityKey ctxKey = 1

func identity(ctx context.Context) *auth.Identity {
	id, _ := ctx.Value(identityKey).(*auth.Identity)
	return id
}

func (s *Server) handleMeta(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, PublicMeta{
		Service: "lab-policy", ContractVersion: ContractVersion, PolicyVersion: engine.PolicyVersion,
	})
}

func (s *Server) subject(w http.ResponseWriter, r *http.Request, id *auth.Identity) (*model.Subject, bool) {
	// Session authentication has already resolved the identity, including
	// any first-visit registration. Handlers only need the committed row.
	sub, err := s.Store.GetSubject(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return nil, false
	}
	return sub, true
}

func (s *Server) handleMe(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	sub, ok := s.subject(w, r, id)
	if !ok {
		return
	}
	sub.IsAdmin = id.IsAdmin
	acct, err := s.Store.GetAccount(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	home, err := s.Store.GetHome(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	grants, err := s.Store.GrantsForSubject(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	pools, err := s.Store.ListPools(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	now := s.now()
	homePayload := homeView(*home)
	homePayload.DiskUsage = s.homeDiskUsage(r.Context(), id.SubjectID, home)
	s.attachStorageLocation(r.Context(), id.SubjectID, home, &homePayload)
	s.attachHomeUsage(r.Context(), id.SubjectID, home, &homePayload)
	out := PublicMe{Subject: subjectView(*sub), Home: homePayload, CSRFToken: id.CSRF,
		Grants: make([]PublicGrant, 0, len(grants)), Pools: make([]PublicPool, 0, len(pools))}
	if s.studentServicesEnabled() {
		out.TrainingAllowance, err = s.Store.TrainingAllowance(r.Context(), id.SubjectID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
	}
	out.Subject.AcademicRole = s.academicLabel(r.Context(), id.SubjectID)
	for _, g := range grants {
		out.Grants = append(out.Grants, grantView(g, now))
	}
	for _, p := range pools {
		out.Pools = append(out.Pools, poolView(p))
	}
	out.Usage = PublicUsageView{Limits: budgetView(acct.Limits), Usage: usageView(acct.Usage),
		Reserved: usageView(acct.Reserved), Effective: effectiveView(acct), UsageSource: "ledger"}
	if _, over := acct.OverBudget(); over {
		out.Usage.OverBudget = true
	}
	writeJSON(w, http.StatusOK, out)
}

func (s *Server) handleMyUsage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	acct, err := s.Store.GetAccount(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := PublicUsageView{Limits: budgetView(acct.Limits), Usage: usageView(acct.Usage),
		Reserved: usageView(acct.Reserved), Effective: effectiveView(acct), UsageSource: "ledger"}
	if _, over := acct.OverBudget(); over {
		out.OverBudget = true
	}
	writeJSON(w, http.StatusOK, out)
}

func (s *Server) handleMyGrants(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	s.listGrants(w, r, store.GrantFilter{SubjectID: &id.SubjectID})
}

func (s *Server) listGrants(w http.ResponseWriter, r *http.Request, f store.GrantFilter) {
	noStore(w)
	f.Limit, f.Cursor = limitCursor(r)
	f.At = s.now()
	for _, v := range r.URL.Query()["state"] {
		switch st := model.GrantState(v); st {
		case model.GrantActive, model.GrantExpired, model.GrantRevoked, model.GrantScheduled, model.GrantExhausted, model.GrantInUse:
			f.States = append(f.States, st)
		default:
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid grant state"))
			return
		}
	}
	grants, next, err := s.Store.ListGrants(r.Context(), f)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := make([]PublicGrant, 0, len(grants))
	for _, g := range grants {
		out = append(out, grantView(g, f.At))
	}
	writeJSON(w, http.StatusOK, page(out, next))
}

func (s *Server) handleMyHome(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	home, err := s.Store.GetHome(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	view := homeView(*home)
	// No trusted personal_disk_usage_v1 metadata has been observed yet. Never
	// substitute Longhorn physical size or zero; values remain null.
	view.DiskUsage = s.homeDiskUsage(r.Context(), id.SubjectID, home)
	s.attachStorageLocation(r.Context(), id.SubjectID, home, &view)
	s.attachHomeUsage(r.Context(), id.SubjectID, home, &view)
	writeJSON(w, http.StatusOK, view)
}

func (s *Server) handlePools(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	pools, err := s.Store.ListPools(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := make([]PublicPool, 0, len(pools))
	for _, p := range pools {
		out = append(out, poolView(p))
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": out})
}

func (s *Server) handleListRequests(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	f := store.RequestFilter{SubjectID: &id.SubjectID}
	f.Limit, f.Cursor = limitCursor(r)
	for _, v := range r.URL.Query()["status"] {
		f.Statuses = append(f.Statuses, model.RequestStatus(v))
	}
	items, next, err := s.Store.ListRequests(r.Context(), f)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	views := make([]PublicRequest, 0, len(items))
	for _, it := range items {
		views = append(views, requestView(it))
	}
	writeJSON(w, http.StatusOK, page(views, next))
}

func (s *Server) handleGetRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	reqID, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	req, err := s.Store.GetRequest(r.Context(), reqID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if req.SubjectID != id.SubjectID {
		writeErr(w, r, model.NewError(model.CodeNotFound, "request not found"))
		return
	}
	writeJSON(w, http.StatusOK, requestView(*req))
}

type gpuSelection struct {
	TypeID string `json:"type_id"`
	Count  int    `json:"count"`
}

type createRequestBody struct {
	Pool            model.PoolID  `json:"pool"`
	GPUTier         string        `json:"gpu_tier"`
	GPUScope        string        `json:"gpu_scope"`
	GPUCount        int           `json:"gpu_count"`
	Spec            model.Spec    `json:"spec"`
	GPU             *gpuSelection `json:"gpu,omitempty"`
	DurationSeconds int64         `json:"duration_seconds"`
	Reason          string        `json:"reason"`
	WorkspaceID     *uuid.UUID    `json:"workspace_id"`
}

func (s *Server) handleCreateRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	sub, ok := s.subject(w, r, id)
	if !ok {
		return
	}
	var body createRequestBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.GPUTier != "" {
		wantPool := model.PoolGPUStandard
		if body.GPUTier == "premium" {
			wantPool = model.PoolGPUPremium
		}
		if (body.GPUTier != "standard" && body.GPUTier != "premium") || body.Pool != wantPool {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "gpu_tier must match a GPU pool"))
			return
		}
		if body.Spec.GPUTypeID != "" {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "select gpu_type_id at workspace creation, not in a tier request"))
			return
		}
		count := body.GPUCount
		if count == 0 && body.GPU != nil {
			count = body.GPU.Count
		}
		if count == 0 {
			count = 1
		}
		if count < 1 || count > 16 {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "gpu_count must be between 1 and 16"))
			return
		}
		if body.Pool == model.PoolGPUPremium {
			body.Spec.GPUPremium = count
		} else {
			body.Spec.GPUStandard = count
		}
		body.Spec.GPUTypeID = ""
	} else if body.GPU != nil {
		if body.GPU.Count < 1 || body.GPU.Count > 16 || body.Pool == model.PoolCPU {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "GPU selection requires a GPU pool and whole-card count"))
			return
		}
		body.Spec.GPUTypeID = body.GPU.TypeID
		if body.Pool == model.PoolGPUPremium {
			body.Spec.GPUPremium = body.GPU.Count
		} else {
			body.Spec.GPUStandard = body.GPU.Count
		}
	}
	if body.Spec.GPUStandard+body.Spec.GPUPremium > 0 && body.Spec.GPUTypeID == "" && body.GPUTier == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "gpu_type_id is required for a GPU request"))
		return
	}
	if body.Spec.GPUTypeID != "" {
		gt, err := s.Store.GetGPUType(r.Context(), body.Spec.GPUTypeID)
		if err != nil || !gt.Schedulable || !gt.WholeCard || !gt.CapacityKnown ||
			gt.Available == nil || *gt.Available < body.Spec.GPUStandard+body.Spec.GPUPremium ||
			(body.Pool == model.PoolGPUPremium) != (gt.Tier == "premium") {
			writeErr(w, r, model.NewError(model.CodeConflict, "the requested GPU type is unknown, unschedulable, or out of capacity"))
			return
		}
	}
	if body.Spec.ScratchBytes > 0 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "scratch is disabled for this round"))
		return
	}
	if body.Pool == model.PoolSystem || !body.Pool.Valid() {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid pool"))
		return
	}
	if body.Reason == "" || len(body.Reason) > 2000 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
		return
	}
	if body.DurationSeconds < 60 || body.DurationSeconds > 2592000 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "duration_seconds out of range"))
		return
	}
	if body.GPUScope == model.TrainingGrant {
		enabled, err := s.trainingEnabled(r, id.SubjectID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		if !enabled {
			writeErr(w, r, store.ErrNotFound)
			return
		}
	}
	extraRequest := body.GPUTier != "" && (body.GPUScope == "tier_extra" || body.GPUScope == model.TrainingGrant)
	if engine.TierAllows(sub.Tier, body.Pool) && !extraRequest {
		writeErr(w, r, model.NewError(model.CodeConflict,
			"the current tier already allows this pool; no approval is required").
			WithDetail("reason", "approval_not_required"))
		return
	}
	scope := ""
	if body.GPUTier != "" {
		scope = "tier"
		if extraRequest {
			scope = body.GPUScope
		} else if body.GPUScope != "" && body.GPUScope != "tier" {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid GPU scope"))
			return
		}
	} else if body.GPUScope != "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "gpu_scope requires gpu_tier"))
		return
	} else if body.Spec.GPUStandard+body.Spec.GPUPremium > 0 {
		scope = "type"
	}
	req, created, err := s.Store.CreateRequest(r.Context(), store.CreateRequestInput{
		SubjectID: id.SubjectID, Pool: body.Pool, Spec: body.Spec, GPUScope: scope,
		DurationSeconds: body.DurationSeconds, Reason: body.Reason, WorkspaceID: body.WorkspaceID, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	status := http.StatusOK
	if created {
		status = http.StatusCreated
	}
	if !created {
		w.Header().Set("Idempotency-Replayed", "true")
		status = http.StatusConflict
	}
	writeJSON(w, status, requestView(*req))
}

func (s *Server) handleCancelRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	reqID, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body struct {
		Reason string `json:"reason"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	req, err := s.Store.CancelRequest(r.Context(), reqID, id.SubjectID, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, requestView(*req))
}

func (s *Server) now() time.Time {
	if s.Now != nil {
		return s.Now().UTC()
	}
	return time.Now().UTC()
}

func limitCursor(r *http.Request) (int, string) {
	limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	return limit, r.URL.Query().Get("cursor")
}

func page(items any, next string) map[string]any {
	var cursor any
	if next != "" {
		cursor = next
	}
	return map[string]any{"items": items, "next_cursor": cursor}
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeErr(w http.ResponseWriter, r *http.Request, err error) {
	var me *model.Error
	if !errors.As(err, &me) {
		if errors.Is(err, store.ErrNotFound) {
			me = model.NewError(model.CodeNotFound, "object not found")
		} else {
			me = model.NewError(model.CodeInternal, "internal error")
		}
	}
	if me.RequestID == "" {
		me.RequestID = requestIDFrom(r)
	}
	writeJSON(w, me.Code.HTTPStatus(), me)
}

type reqIDKey struct{}

func requestIDFrom(r *http.Request) string {
	if v, ok := r.Context().Value(reqIDKey{}).(string); ok {
		return v
	}
	return ""
}

func (s *Server) requestID(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		id := uuid.NewString()
		w.Header().Set("X-Request-Id", id)
		next.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), reqIDKey{}, id)))
	})
}

func (s *Server) recoverer(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		defer func() {
			if rec := recover(); rec != nil {
				s.Logger.Error("panic serving request", "path", r.URL.Path, "panic", rec)
				writeErr(w, r, model.NewError(model.CodeInternal, "internal error"))
			}
		}()
		next.ServeHTTP(w, r)
	})
}

// BodyHash is used by the bridge and by tests when signing.
func BodyHash(b []byte) string {
	sum := sha256.Sum256(b)
	return hex.EncodeToString(sum[:])
}
