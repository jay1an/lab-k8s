package httpapi

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

// SessionTokenHeader is accepted alongside the Coder session cookie.
const SessionTokenHeader = "Coder-Session-Token"

// PublicHandler serves the user-facing platform API. It is the only handler a
// gateway may expose.
func (s *Server) PublicHandler() http.Handler {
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
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("ok"))
	})
	// Anything under /internal is not part of the public surface.
	mux.HandleFunc("/internal/", func(w http.ResponseWriter, r *http.Request) {
		http.NotFound(w, r)
	})
	return s.recoverer(s.requestID(mux))
}

// InternalHandler serves the service API. It must be bound to a listener that
// the public gateway cannot reach.
func (s *Server) InternalHandler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /internal/v1/admission/decide", s.service("runtime")(s.handleDecide))
	mux.HandleFunc("GET /internal/v1/runtime/desired-state", s.service("runtime")(s.handleDesiredState))
	mux.HandleFunc("POST /internal/v1/runtime/namespaces", s.service("runtime")(s.handleNamespaceStatus))
	mux.HandleFunc("POST /internal/v1/runtime/observations", s.service("runtime", "storage")(s.handleObservations))
	mux.HandleFunc("POST /internal/v1/workspaces/admit", s.service("provisioner")(s.handleAdmit))
	mux.HandleFunc("POST /internal/v1/workspaces/{workspace_id}/binding", s.service("provisioner")(s.handleRegisterBinding))
	mux.HandleFunc("POST /internal/v1/workspaces/{workspace_id}/released", s.service("runtime")(s.handleWorkspaceReleased))
	mux.HandleFunc("POST /internal/v1/storage/tasks/claim", s.service("storage")(s.handleClaimTask))
	mux.HandleFunc("POST /internal/v1/storage/tasks/{task_id}/report", s.service("storage")(s.handleReportTask))
	mux.HandleFunc("GET /internal/v1/debug/healthz", s.service("runtime")(func(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	}))
	mux.HandleFunc("/api/", func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) })
	return s.recoverer(s.requestID(mux))
}

// public authenticates a Coder session and resolves the Lab-side admin flag.
func (s *Server) public(h func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		token := sessionToken(r)
		if token == "" {
			writeErr(w, r, model.NewError(model.CodeUnauthenticated, "a Coder session is required"))
			return
		}
		user, err := s.Coder.ValidateSession(r.Context(), token)
		if err != nil {
			if errors.Is(err, coder.ErrUnauthorized) {
				writeErr(w, r, model.NewError(model.CodeUnauthenticated, "the Coder session is not valid"))
				return
			}
			writeErr(w, r, model.NewError(model.CodeUnavailable,
				"the Coder API is unavailable; try again later").WithRetryable())
			return
		}
		if user.Status != "" && user.Status != "active" {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "the account is not active").
				WithDetail("reason", "account_not_active"))
			return
		}
		if _, err := s.Store.EnsureSubject(r.Context(), user.ID, user.Username, ""); err != nil {
			writeErr(w, r, err)
			return
		}
		isAdmin, err := s.Store.IsAdmin(r.Context(), user.ID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		h(w, r, &auth.Identity{SubjectID: user.ID, SubjectName: user.Username, IsAdmin: isAdmin})
	}
}

// service authenticates an internal caller by Bearer token and enforces the
// role. A user session is never accepted here, and a service token is never
// accepted on the public handler.
func (s *Server) service(roles ...string) func(func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
	allowed := map[string]bool{}
	for _, role := range roles {
		allowed[role] = true
	}
	return func(h func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			token := bearerToken(r)
			if token == "" {
				writeErr(w, r, model.NewError(model.CodeUnauthenticated, "a service bearer token is required"))
				return
			}
			role, ok := s.Tokens[token]
			if !ok {
				writeErr(w, r, model.NewError(model.CodeUnauthenticated, "the service token is not valid"))
				return
			}
			if !allowed[role] {
				writeErr(w, r, model.NewError(model.CodeAccessDenied,
					"this service role may not call this endpoint").
					WithDetail("reason", "role_not_permitted").
					WithDetail("role", role))
				return
			}
			h(w, r, &auth.Identity{Service: role})
		}
	}
}

func sessionToken(r *http.Request) string {
	if v := strings.TrimSpace(r.Header.Get(SessionTokenHeader)); v != "" {
		return v
	}
	if c, err := r.Cookie("CoderSessionToken"); err == nil {
		return c.Value
	}
	return ""
}

func bearerToken(r *http.Request) string {
	h := r.Header.Get("Authorization")
	if strings.HasPrefix(h, "Bearer ") {
		return strings.TrimSpace(strings.TrimPrefix(h, "Bearer "))
	}
	return ""
}

// subjectFor is used by internal handlers that need the caller subject id from
// the request body after it has been validated against Coder.
func mustUUID(v string) (uuid.UUID, bool) {
	id, err := uuid.Parse(v)
	return id, err == nil
}

var _ = context.Background
var _ = json.Marshal
