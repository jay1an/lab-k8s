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
	"io"
	"log/slog"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// ContractVersion is the OpenAPI version this build implements.
const ContractVersion = "1.0.0"

// Server wires the store and the envelope verifier to HTTP.
type Server struct {
	Store    *store.PG
	Verifier *auth.Verifier
	Logger   *slog.Logger
	Now      func() time.Time
}

type ctxKey int

const identityKey ctxKey = 1

func identity(ctx context.Context) *auth.Identity {
	id, _ := ctx.Value(identityKey).(*auth.Identity)
	return id
}

// Handler builds the full router.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()

	mux.HandleFunc("GET /api/v2/lab/platform/meta", s.handleMeta)
	mux.HandleFunc("GET /api/v2/lab/platform/me", s.public(s.handleMe))
	mux.HandleFunc("GET /api/v2/lab/platform/me/usage", s.public(s.handleMyUsage))
	mux.HandleFunc("GET /api/v2/lab/platform/me/grants", s.public(s.handleMyGrants))
	mux.HandleFunc("GET /api/v2/lab/platform/me/home", s.public(s.handleMyHome))
	mux.HandleFunc("GET /api/v2/lab/platform/pools", s.public(s.handlePools))
	mux.HandleFunc("GET /api/v2/lab/platform/requests", s.public(s.handleListRequests))
	mux.HandleFunc("POST /api/v2/lab/platform/requests", s.public(s.handleCreateRequest))
	mux.HandleFunc("GET /api/v2/lab/platform/requests/{request_id}", s.public(s.handleGetRequest))
	mux.HandleFunc("POST /api/v2/lab/platform/requests/{request_id}/cancel", s.public(s.handleCancelRequest))

	mux.HandleFunc("GET /api/v2/lab/platform/admin/requests", s.public(s.handleAdminListRequests))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/requests/{request_id}/approve", s.public(s.handleApprove))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/requests/{request_id}/reject", s.public(s.handleReject))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/grants", s.public(s.handleAdminListGrants))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/grants/{grant_id}/revoke", s.public(s.handleRevoke))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users", s.public(s.handleAdminListUsers))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}", s.public(s.handleAdminGetUser))
	mux.HandleFunc("PATCH /api/v2/lab/platform/admin/users/{coder_user_id}", s.public(s.handleAdminUpdateUser))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}/home", s.public(s.handleAdminGetHome))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/users/{coder_user_id}/home", s.public(s.handleAdminProvisionHome))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/audit", s.public(s.handleAdminAudit))

	mux.HandleFunc("POST /api/v2/lab/platform/internal/v1/admission/workspace-build", s.internal(s.handleAdmit))
	mux.HandleFunc("POST /api/v2/lab/platform/internal/v1/reservations/{reservation_id}/commit", s.internal(s.handleCommit))
	mux.HandleFunc("POST /api/v2/lab/platform/internal/v1/reservations/{reservation_id}/release", s.internal(s.handleRelease))
	mux.HandleFunc("POST /api/v2/lab/platform/internal/v1/workspaces/{workspace_id}/released", s.internal(s.handleWorkspaceReleased))
	mux.HandleFunc("POST /api/v2/lab/platform/internal/v1/usage", s.internal(s.handleUsage))
	mux.HandleFunc("POST /api/v2/lab/platform/internal/v1/bindings", s.internal(s.handleRegisterBinding))
	mux.HandleFunc("GET /api/v2/lab/platform/internal/v1/bindings/{workspace_id}", s.internal(s.handleGetBinding))
	mux.HandleFunc("GET /api/v2/lab/platform/internal/v1/snapshot/{coder_user_id}", s.internal(s.handleSnapshot))
	mux.HandleFunc("GET /api/v2/lab/platform/internal/v1/namespace-desired-state/{coder_user_id}", s.internal(s.handleNamespaceDesired))
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok"))
	})

	return s.recoverer(s.requestID(mux))
}

// public verifies a signed user envelope. Internal callers must not use it.
func (s *Server) public(h func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
	return s.guard(h, false)
}

// internal verifies a signed service envelope.
func (s *Server) internal(h func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
	return s.guard(h, true)
}

func (s *Server) guard(h func(http.ResponseWriter, *http.Request, *auth.Identity), internal bool) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		body, err := io.ReadAll(io.LimitReader(r.Body, 4<<20))
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "cannot read body"))
			return
		}
		_ = r.Body.Close()
		subject := r.Header.Get("X-Lab-Subject")
		service := r.Header.Get("X-Lab-Service")
		admin := r.Header.Get("X-Lab-Admin")
		if internal && service == "" {
			writeErr(w, r, model.NewError(model.CodeUnauthenticated, "service identity required"))
			return
		}
		if !internal && subject == "" {
			writeErr(w, r, model.NewError(model.CodeUnauthenticated, "no verified subject"))
			return
		}
		if subject == "" && internal {
			subject = r.Header.Get("X-Lab-Impersonated-Subject")
		}
		id, verr := s.Verifier.Verify(r.Method, r.URL.Path, r.Header.Get("X-Lab-Timestamp"),
			r.Header.Get("X-Lab-Nonce"), subject, service, admin, r.Header.Get("X-Lab-Signature"), body)
		if verr != nil {
			s.Logger.Warn("rejected unsigned request", "path", r.URL.Path, "err", verr)
			writeErr(w, r, model.NewError(model.CodeUnauthenticated, "request signature is not valid"))
			return
		}
		id.SubjectName = r.Header.Get("X-Lab-Subject-Name")
		ctx := context.WithValue(r.Context(), identityKey, id)
		r = r.WithContext(ctx)
		r.Body = io.NopCloser(strings.NewReader(string(body)))
		h(w, r, id)
	}
}

func (s *Server) handleMeta(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"service": "lab-policy", "contract_version": ContractVersion,
		"policy_version": engine.PolicyVersion,
	})
}

func (s *Server) subject(w http.ResponseWriter, r *http.Request, id *auth.Identity) (*model.Subject, bool) {
	name := id.SubjectName
	if name == "" {
		name = id.SubjectID.String()
	}
	sub, err := s.Store.EnsureSubject(r.Context(), id.SubjectID, name, "")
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
	over := false
	if _, o := acct.OverBudget(); o {
		over = true
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"subject": *sub,
		"usage": map[string]any{
			"limits": acct.Limits, "usage": acct.Usage, "reserved": acct.Reserved,
			"effective": acct.Effective(), "usage_source": "ledger", "over_budget": over,
		},
		"grants": grants, "home": home, "pools": pools,
	})
}

func (s *Server) handleMyUsage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	acct, err := s.Store.GetAccount(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	over := false
	if _, o := acct.OverBudget(); o {
		over = true
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"limits": acct.Limits, "usage": acct.Usage, "reserved": acct.Reserved,
		"effective": acct.Effective(), "usage_source": "ledger", "over_budget": over,
	})
}

func (s *Server) handleMyGrants(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	grants, err := s.Store.GrantsForSubject(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": grants})
}

func (s *Server) handleMyHome(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	home, err := s.Store.GetHome(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, home)
}

func (s *Server) handlePools(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	pools, err := s.Store.ListPools(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if pools == nil {
		pools = []model.Pool{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": pools})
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
	if items == nil {
		items = []model.AccessRequest{}
	}
	writeJSON(w, http.StatusOK, page(items, next))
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
	writeJSON(w, http.StatusOK, req)
}

type createRequestBody struct {
	Pool            model.PoolID `json:"pool"`
	Spec            model.Spec   `json:"spec"`
	DurationSeconds int64        `json:"duration_seconds"`
	Reason          string       `json:"reason"`
	WorkspaceID     *uuid.UUID   `json:"workspace_id"`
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
	if engine.TierAllows(sub.Tier, body.Pool) {
		writeErr(w, r, model.NewError(model.CodeConflict,
			"the current tier already allows this pool; no approval is required").
			WithDetail("reason", "approval_not_required"))
		return
	}
	req, created, err := s.Store.CreateRequest(r.Context(), store.CreateRequestInput{
		SubjectID: id.SubjectID, Pool: body.Pool, Spec: body.Spec, DurationSeconds: body.DurationSeconds,
		Reason: body.Reason, WorkspaceID: body.WorkspaceID, Now: s.now(),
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
	}
	writeJSON(w, status, req)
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
	writeJSON(w, http.StatusOK, req)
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
