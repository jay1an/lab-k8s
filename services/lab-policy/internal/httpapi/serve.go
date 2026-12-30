package httpapi

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

// SessionTokenHeader is the explicit CLI header. Browsers use the official
// cookie below, whose name is fixed by the Coder SDK.
const (
	SessionTokenHeader = "Coder-Session-Token"
	SessionCookieName  = "coder_session_token"
	CSRFHeader         = "X-Lab-CSRF"
)

// PublicHandler serves the user-facing platform API. It is the only handler a
// gateway may expose.
func (s *Server) PublicHandler() http.Handler {
	mux := http.NewServeMux()
	s.registerPublic(mux)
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

// Public API routes have one registration path. The contract test records
// exactly the patterns handed to net/http, including feature-gated handlers.
type publicRoutes interface {
	HandleFunc(string, func(http.ResponseWriter, *http.Request))
}

func (s *Server) registerPublic(mux publicRoutes) {
	s.registerTraining(mux)
	mux.HandleFunc("GET /api/v2/lab/platform/meta", s.handleMeta)
	mux.HandleFunc("GET /api/v2/lab/platform/me", s.public(s.handleMe))
	mux.HandleFunc("GET /api/v2/lab/platform/me/gpu-credits", s.public(s.handleMyCredits))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/gpu-credits", s.public(s.handleCreditOverview))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/gpu-activity", s.public(s.handleGPUActivity))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/gpu-history", s.public(s.handleGPUHistory))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}/gpu-credits", s.public(s.handleAdminCredits))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/users/{coder_user_id}/gpu-credits/additions", s.public(s.handleAdminCredits))
	mux.HandleFunc("GET /api/v2/lab/platform/me/usage", s.public(s.handleMyUsage))
	mux.HandleFunc("GET /api/v2/lab/platform/me/grants", s.public(s.handleMyGrants))
	mux.HandleFunc("GET /api/v2/lab/platform/me/gpu-authorizations", s.public(s.handleMyGPUAuthorizations))
	mux.HandleFunc("GET /api/v2/lab/platform/me/home", s.public(s.handleMyHome))
	mux.HandleFunc("GET /api/v2/lab/platform/me/storage-access", s.public(s.handleMyStorageAccess))
	mux.HandleFunc("GET /api/v2/lab/platform/me/home/backup-settings", s.public(s.handleGetHomeBackupSettings))
	mux.HandleFunc("PUT /api/v2/lab/platform/me/home/backup-settings", s.public(s.handleSetHomeBackupSettings))
	mux.HandleFunc("POST /api/v2/lab/platform/me/home/backups", s.public(s.handleRequestHomeBackup))
	mux.HandleFunc("GET /api/v2/lab/platform/me/home/backups", s.public(s.handleListHomeBackups))
	mux.HandleFunc("GET /api/v2/lab/platform/me/ssd", s.public(s.handleMySSD))
	mux.HandleFunc("GET /api/v2/lab/platform/me/ssd/sync-settings", s.public(s.handleMySSDSyncSettings))
	mux.HandleFunc("PUT /api/v2/lab/platform/me/ssd/sync-settings", s.public(s.handleUpdateMySSDSyncSettings))
	mux.HandleFunc("POST /api/v2/lab/platform/me/ssd/sync", s.public(s.handleRequestMySSDSync))
	mux.HandleFunc("GET /api/v2/lab/platform/pools", s.public(s.handlePools))
	mux.HandleFunc("GET /api/v2/lab/platform/gpu-types", s.public(s.handleListGPUTypes))
	mux.HandleFunc("GET /api/v2/lab/platform/workspace-images", s.public(s.handleListWorkspaceImages))
	mux.HandleFunc("GET /api/v2/lab/platform/personal-images/capabilities", s.public(s.handlePersonalCapabilities))
	mux.HandleFunc("POST /api/v2/lab/platform/personal-images", s.personalOwner(s.handleCreatePersonalImage))
	mux.HandleFunc("GET /api/v2/lab/platform/personal-images", s.personalOwner(s.handleListMyPersonalImages))
	mux.HandleFunc("GET /api/v2/lab/platform/personal-images/{id}", s.personalOwner(s.handleGetPersonalImage))
	mux.HandleFunc(personalChunkRoute, s.personalOwner(s.handlePersonalChunk))
	mux.HandleFunc(personalCompleteRoute, s.personalOwner(s.handlePersonalComplete))
	mux.HandleFunc("POST /api/v2/lab/platform/personal-images/{id}/retry", s.personalOwner(s.handlePersonalRetry))
	mux.HandleFunc("POST /api/v2/lab/platform/personal-images/{id}/revoke", s.personalOwner(s.handlePersonalRevoke))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/personal-images", s.public(s.handleAdminListPersonalImages))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/personal-images/{id}/approve", s.public(s.handleAdminPersonalAction("approve")))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/personal-images/{id}/reject", s.public(s.handleAdminPersonalAction("reject")))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/personal-images/{id}/publish", s.public(s.handleAdminPersonalAction("publish")))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/personal-images/{id}/revoke", s.public(s.handleAdminPersonalAction("revoke")))
	mux.HandleFunc("GET /api/v2/lab/platform/environments", s.public(s.handleListEnvironments))
	mux.HandleFunc("GET /api/v2/lab/platform/environments/{environment_id}", s.public(s.handleGetEnvironment))
	mux.HandleFunc("GET /api/v2/lab/platform/image-requests", s.public(s.handleListMyImageRequests))
	mux.HandleFunc("POST /api/v2/lab/platform/image-requests", s.public(s.handleCreateImageRequest))
	mux.HandleFunc("GET /api/v2/lab/platform/image-requests/{request_id}", s.public(s.handleGetImageRequest))
	mux.HandleFunc("POST /api/v2/lab/platform/image-requests/{request_id}/cancel", s.public(s.handleCancelImageRequest))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/image-requests", s.public(s.handleAdminListImageRequests))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/image-requests/{request_id}/review", s.public(s.handleAdminReviewImageRequest))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/image-requests/{request_id}/progress", s.public(s.handleAdminProgressImageRequest))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/environments", s.public(s.handleAdminListEnvironments))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/environments", s.public(s.handleAdminCreateEnvironment))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/environments/{environment_id}/versions", s.public(s.handleAdminCreateEnvironmentVersion))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/environments/{environment_id}/versions/{version_id}/publish", s.public(s.handleAdminPublishEnvironmentVersion))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/environments/{environment_id}/versions/{version_id}/status", s.public(s.handleAdminSetEnvironmentVersionStatus))
	mux.HandleFunc("GET /api/v2/lab/platform/resources/snapshot", s.public(s.handleResourcesSnapshot))
	mux.HandleFunc("GET /api/v2/lab/platform/workspaces", s.public(s.handleListWorkspaces))
	mux.HandleFunc("GET /api/v2/lab/platform/workspaces/{workspace_id}/connections", s.public(s.handleWorkspaceConnections))
	mux.HandleFunc("GET /api/v2/lab/platform/workspaces/{workspace_id}/usage", s.public(s.handleWorkspaceUsage))
	mux.HandleFunc("GET /api/v2/lab/platform/requests", s.public(s.handleListRequests))
	mux.HandleFunc("POST /api/v2/lab/platform/requests", s.public(s.handleCreateRequest))
	mux.HandleFunc("GET /api/v2/lab/platform/requests/{request_id}", s.public(s.handleGetRequest))
	mux.HandleFunc("POST /api/v2/lab/platform/requests/{request_id}/cancel", s.public(s.handleCancelRequest))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/requests", s.public(s.handleAdminListRequests))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/requests/{request_id}/approve", s.public(s.handleApprove))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/requests/{request_id}/reject", s.public(s.handleReject))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/grants", s.public(s.handleAdminListGrants))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/grants/{grant_id}/revoke", s.public(s.handleRevoke))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/student-services/{id}", s.public(s.changeStudentServices))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/members", s.public(s.handleMembers))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/members", s.public(s.handleCreateMember))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/members/{request_id}/display-name", s.public(s.handleMemberName))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/members/{request_id}/password", s.public(s.handleMemberPassword))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/resource-templates", s.public(s.handleResourceTemplates))
	mux.HandleFunc("PUT /api/v2/lab/platform/admin/resource-templates/{template_id}", s.public(s.handleResourceTemplates))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/resource-templates/{template_id}/archive", s.public(s.handleResourceTemplates))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users", s.public(s.handleAdminListUsers))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}", s.public(s.handleAdminGetUser))
	mux.HandleFunc("PATCH /api/v2/lab/platform/admin/users/{coder_user_id}", s.public(s.handleReplacedMemberEditor))
	mux.HandleFunc("PATCH /api/v2/lab/platform/admin/users/{coder_user_id}/settings", s.public(s.handleAdminUpdateUser))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}/home", s.public(s.handleAdminGetHome))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}/ssd", s.public(s.handleAdminGetSSD))
	mux.HandleFunc("PATCH /api/v2/lab/platform/admin/users/{coder_user_id}/ssd", s.public(s.handleAdminSetSSDDesired))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/users/{coder_user_id}/ssd/provision", s.public(s.handleAdminProvisionSSD))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/ssd/tasks", s.public(s.handleAdminListSSDTasks))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/users/{coder_user_id}/home", s.public(s.handleAdminProvisionHome))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/users/{coder_user_id}/onboarding", s.public(s.handleStudentSetup))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/users/{coder_user_id}/onboarding", s.public(s.handleStudentSetup))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/audit", s.public(s.handleAdminAudit))
	mux.HandleFunc("GET /api/v2/lab/platform/admin/exchange", s.public(s.handleAdminListExchange))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/exchange/bindings", s.public(s.handleAdminImportExchange))
	mux.HandleFunc("POST /api/v2/lab/platform/admin/exchange/{storage_id}/revoke", s.public(s.handleAdminRevokeExchange))
}

// InternalHandler serves the service API. It must be bound to a listener that
// the public gateway cannot reach.
func (s *Server) InternalHandler() http.Handler {
	mux := http.NewServeMux()
	s.registerTrainingRuntime(mux)
	mux.HandleFunc("POST /internal/v1/admission/decide", s.service("runtime")(s.handleDecide))
	mux.HandleFunc("GET /internal/v1/runtime/desired-state", s.service("runtime")(s.handleDesiredState))
	mux.HandleFunc("GET /internal/v1/workspaces/{workspace_id}/active-pods", s.service("runtime")(s.handleActivePods))
	mux.HandleFunc("GET /internal/v1/gpu/extra-expirations", s.service("runtime", "pilot-expiry")(s.handleExtraExpirations))
	mux.HandleFunc("POST /internal/v1/gpu/extra-lease/verify", s.service("runtime", "pilot-expiry")(s.handleExtraLeaseVerify))
	mux.HandleFunc("PUT /internal/v1/gpu-types/{type_id}", s.service("runtime")(s.handleRefreshGPUType))
	mux.HandleFunc("POST /internal/v1/gpu-types/refresh", s.service("runtime")(s.handleRefreshGPUFromResources))
	mux.HandleFunc("POST /internal/v1/runtime/namespaces", s.service("runtime")(s.handleNamespaceStatus))
	mux.HandleFunc("POST /internal/v1/runtime/observations", s.service("runtime", "storage")(s.handleObservations))
	s.registerStudentSync(mux)
	mux.HandleFunc("POST /internal/v1/storage/exchange/observations", s.service("storage")(s.handleExchangeObservation))
	mux.HandleFunc("POST /internal/v1/storage/exchange/status", s.service("exchange-sync")(s.handleExchangeStatus))
	mux.HandleFunc("GET /internal/v1/storage/exchange/bindings/{storage_id}", s.service("runtime", "storage", "exchange-sync")(s.handleExchangeState))
	mux.HandleFunc("POST /internal/v1/storage/exchange/{storage_id}/restore", s.service("exchange-restore")(s.handleExchangeRestore))
	mux.HandleFunc("GET /internal/r57/jobs/{id}", s.service("personal-image-w1")(s.handlePersonalJob))
	mux.HandleFunc("POST /internal/v1/workspaces/admit", s.service("provisioner")(s.handleAdmit))
	mux.HandleFunc("POST /internal/v1/workspaces/{workspace_id}/binding", s.service("provisioner")(s.handleRegisterBinding))
	mux.HandleFunc("POST /internal/v1/workspaces/{workspace_id}/released", s.service("runtime")(s.handleWorkspaceReleased))
	mux.HandleFunc("POST /internal/v1/workspaces/{workspace_id}/released-never-created", s.service("runtime")(s.handleWorkspaceNeverCreatedReleased))
	mux.HandleFunc("POST /internal/v1/storage/tasks/claim", s.service("storage")(s.handleClaimTask))
	mux.HandleFunc("POST /internal/v1/storage/ssd/identities", s.service("storage")(s.handleRegisterSSDIdentity))
	mux.HandleFunc("POST /internal/v1/storage/ssd/tasks/claim", s.service("storage")(s.handleClaimSSDTask))
	mux.HandleFunc("POST /internal/v1/storage/ssd/tasks/{task_id}/report", s.service("storage")(s.handleReportSSDTask))
	mux.HandleFunc("POST /internal/v1/storage/ssd/tasks/{task_id}/renew", s.service("storage")(s.handleRenewSSDTask))
	mux.HandleFunc("POST /internal/v1/runtime/ssd/spaces/{space_id}/binding-status", s.service("runtime")(s.handleSSDBindingStatus))
	mux.HandleFunc("POST /internal/v1/storage/tasks/{task_id}/report", s.service("storage")(s.handleReportTask))
	mux.HandleFunc("POST /internal/v1/storage/home/identities", s.service("storage")(s.handleRegisterHomeIdentity))
	mux.HandleFunc("POST /internal/v1/storage/home/observations", s.service("storage")(s.handleHomeObservation))
	mux.HandleFunc("POST /internal/v1/storage/home/backups/claim", s.service("storage")(s.handleClaimHomeBackup))
	mux.HandleFunc("POST /internal/v1/storage/home/backups/observations", s.service("storage")(s.handleRecordScheduledHomeBackup))
	mux.HandleFunc("POST /internal/v1/storage/tasks/{task_id}/init", s.service("storage")(s.handleReportHomeInit))
	mux.HandleFunc("POST /internal/v1/storage/home/backups/{backup_id}/report", s.service("storage")(s.handleReportHomeBackup))
	mux.HandleFunc("GET /internal/v1/debug/healthz", s.service("runtime")(func(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	}))
	mux.HandleFunc("/api/", func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) })
	return s.recoverer(s.requestID(mux))
}

// public authenticates a Coder session and resolves the Lab-side admin flag.
func (s *Server) public(h func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
	return s.authenticated(h, false)
}

func (s *Server) personalOwner(h func(http.ResponseWriter, *http.Request, *auth.Identity)) http.HandlerFunc {
	return s.authenticated(h, true)
}

func (s *Server) authenticated(h func(http.ResponseWriter, *http.Request, *auth.Identity), ownerRoute bool) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		headerTok := strings.TrimSpace(r.Header.Get(SessionTokenHeader))
		cookieTok := ""
		if c, err := r.Cookie(SessionCookieName); err == nil {
			cookieTok = c.Value
		}
		if headerTok != "" && cookieTok != "" && headerTok != cookieTok {
			writeErr(w, r, model.NewError(model.CodeUnauthenticated,
				"cookie and header carry different sessions"))
			return
		}
		token := headerTok
		fromCookie := false
		if token == "" {
			token = cookieTok
			fromCookie = token != ""
		}
		if token == "" {
			writeErr(w, r, model.NewError(model.CodeUnauthenticated, "a Coder session is required"))
			return
		}
		origin := r.Header.Get("Origin")
		if origin != "" && !s.originAllowed(origin) {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "the request origin is not allowed").
				WithDetail("reason", "origin_not_allowed"))
			return
		}
		if isUnsafe(r.Method) && fromCookie {
			if origin == "" {
				writeErr(w, r, model.NewError(model.CodeAccessDenied,
					"cookie writes require an allowed Origin").WithDetail("reason", "origin_missing"))
				return
			}
			want := s.csrfToken(token)
			if r.Header.Get(CSRFHeader) != want {
				writeErr(w, r, model.NewError(model.CodeAccessDenied, "a valid CSRF token is required").
					WithDetail("reason", "csrf_missing_or_invalid"))
				return
			}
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
		// Check the current owner scope before returning an idempotent replay.
		if strings.HasPrefix(r.Pattern, "POST /api/v2/lab/platform/training/") {
			enabled, scopeErr := s.trainingEnabled(r, user.ID)
			if scopeErr != nil {
				writeErr(w, r, scopeErr)
				return
			}
			if !enabled {
				writeErr(w, r, model.NewError(model.CodeNotFound, "object not found"))
				return
			}
		}
		if ownerRoute && !s.personalOwnerEnabled(user.ID) {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled for this account"))
			return
		}
		sub, err := s.sessionSubject(r.Context(), user, r.Pattern == "GET /api/v2/lab/platform/me")
		if err != nil {
			writeErr(w, r, err)
			return
		}
		isAdmin, err := s.Store.IsAdmin(r.Context(), user.ID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		// Check admin membership before looking up a previously accepted write.
		if strings.HasPrefix(r.URL.Path, "/api/v2/lab/platform/admin/") && (!isAdmin || sub.Status != model.AccountActive) {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "active platform administrator required").WithDetail("reason", "not_admin"))
			return
		}
		// Limit the body before idempotency reads it. Cached replays have
		// the same privacy requirements as the original account view.
		if strings.HasSuffix(r.Pattern, "/admin/users/{coder_user_id}") || strings.HasSuffix(r.Pattern, "/admin/users/{coder_user_id}/settings") {
			noStore(w)
			r.Body = http.MaxBytesReader(w, r.Body, 32<<10)
		}
		if strings.Contains(r.Pattern, "/gpu-credits") || strings.Contains(r.Pattern, "/admin/resource-templates") || strings.HasSuffix(r.Pattern, "/onboarding") || strings.HasSuffix(r.Pattern, "/{coder_user_id}/home") {
			w.Header().Set("Cache-Control", "no-store")
			r.Body = http.MaxBytesReader(w, r.Body, 4096)
		}
		identity := &auth.Identity{SubjectID: user.ID, SubjectName: user.Username, IsAdmin: isAdmin, CSRF: s.csrfToken(token)}
		if strings.HasPrefix(r.Pattern, "POST /api/v2/lab/platform/admin/members") {
			// Credentials must not enter the shared body hash/replay table.
			// These routes use the durable registration ID instead.
			w.Header().Set("Cache-Control", "no-store")
			h(w, r, identity)
			return
		}
		s.idempotent(h)(w, r, identity)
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

// csrfToken derives a lab-only token bound to the verified session. It is not
// the session and cannot be replayed as one.
func (s *Server) csrfToken(session string) string {
	mac := hmac.New(sha256.New, s.CSRFKey)
	mac.Write([]byte("lab-csrf\x00" + session))
	return hex.EncodeToString(mac.Sum(nil))
}

func (s *Server) originAllowed(origin string) bool {
	if len(s.AllowedOrigins) == 0 {
		// Not configured is not permission: a browser write is refused rather
		// than silently delegated to the gateway.
		return false
	}
	for _, o := range s.AllowedOrigins {
		if strings.EqualFold(strings.TrimRight(o, "/"), strings.TrimRight(origin, "/")) {
			return true
		}
	}
	return false
}

func isUnsafe(method string) bool {
	switch method {
	case http.MethodPost, http.MethodPatch, http.MethodPut, http.MethodDelete:
		return true
	default:
		return false
	}
}

// subjectFor is used by internal handlers that need the caller subject id from
// the request body after it has been validated against Coder.
func mustUUID(v string) (uuid.UUID, bool) {
	id, err := uuid.Parse(v)
	return id, err == nil
}

var _ = context.Background
var _ = json.Marshal
