package httpapi

import (
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) requireAdmin(w http.ResponseWriter, r *http.Request, id *auth.Identity) bool {
	if !id.IsAdmin {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "platform administrator permission required").
			WithDetail("reason", "not_admin"))
		return false
	}
	return true
}

func (s *Server) handleAdminListRequests(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	f := store.RequestFilter{}
	f.Limit, f.Cursor = limitCursor(r)
	if v := r.URL.Query().Get("subject_id"); v != "" {
		sid, err := uuid.Parse(v)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid subject_id"))
			return
		}
		f.SubjectID = &sid
	}
	if v := r.URL.Query().Get("pool"); v != "" {
		p := model.PoolID(v)
		f.Pool = &p
	}
	for _, v := range r.URL.Query()["status"] {
		f.Statuses = append(f.Statuses, model.RequestStatus(v))
	}
	if len(f.Statuses) == 0 {
		f.Statuses = []model.RequestStatus{model.RequestPending}
	}
	items, next, err := s.Store.ListRequests(r.Context(), f)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	views := make([]PublicRequest, 0, len(items))
	for _, it := range items {
		v := requestView(it)
		if sub, err := s.Store.GetSubject(r.Context(), it.SubjectID); err == nil {
			sv := subjectView(*sub)
			v.Subject = &sv
		}
		views = append(views, v)
	}
	writeJSON(w, http.StatusOK, page(views, next))
}

type approveBody struct {
	RunSeconds     int    `json:"run_seconds"`
	GPUCount       int    `json:"gpu_count"`
	ValidFrom      string `json:"valid_from"`
	ValidUntil     string `json:"valid_until"`
	Reason         string `json:"reason"`
	GPULimitChange *struct {
		Pool     string `json:"pool"`
		Expected *int   `json:"expected"`
		Desired  *int   `json:"desired"`
	} `json:"gpu_limit_change"`
}

func (s *Server) handleApprove(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	reqID, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body approveBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	from, err1 := time.Parse(time.RFC3339, body.ValidFrom)
	until, err2 := time.Parse(time.RFC3339, body.ValidUntil)
	if err1 != nil || err2 != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "valid_from and valid_until must be RFC3339"))
		return
	}
	if body.Reason == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
		return
	}
	request, err := s.Store.GetRequest(r.Context(), reqID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if request.Spec.GPUStandard+request.Spec.GPUPremium > 0 && request.Spec.GPUTypeID != "" {
		gt, err := s.Store.GetGPUType(r.Context(), request.Spec.GPUTypeID)
		if err != nil || !gt.Schedulable || !gt.WholeCard || !gt.CapacityKnown ||
			gt.Available == nil || *gt.Available < request.Spec.GPUStandard+request.Spec.GPUPremium ||
			(request.Pool == model.PoolGPUPremium) != (gt.Tier == "premium") {
			writeErr(w, r, model.NewError(model.CodeConflict, "the requested GPU type is unknown, unschedulable, or out of capacity"))
			return
		}
	} else if request.Spec.GPUStandard+request.Spec.GPUPremium > 0 && request.GPUTier == "" {
		writeErr(w, r, model.NewError(model.CodeConflict, "a GPU request has no tier or type"))
		return
	}
	var change *store.GPULimitChange
	if body.GPULimitChange != nil {
		if strings.TrimSpace(body.GPULimitChange.Pool) == "" || body.GPULimitChange.Expected == nil || body.GPULimitChange.Desired == nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "gpu_limit_change requires pool, expected and desired"))
			return
		}
		change = &store.GPULimitChange{Pool: model.PoolID(body.GPULimitChange.Pool), Expected: *body.GPULimitChange.Expected, Desired: *body.GPULimitChange.Desired}
	}
	req, grant, err := s.Store.ApproveRequest(r.Context(), store.ApproveInput{
		RequestID: reqID, GPUCount: body.GPUCount, RunSeconds: body.RunSeconds, ActorID: id.SubjectID, ValidFrom: from, ValidUntil: until,
		Reason: body.Reason, Now: s.now(), GPULimitChange: change,
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"request": requestView(*req), "grant": grantView(*grant, s.now()),
	})
}

func (s *Server) handleReject(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	reqID, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body struct {
		Reason string `json:"reason"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Reason == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
		return
	}
	req, err := s.Store.RejectRequest(r.Context(), reqID, id.SubjectID, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, requestView(*req))
}

func (s *Server) handleAdminListGrants(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	f := store.GrantFilter{}
	if v := r.URL.Query().Get("subject_id"); v != "" {
		sid, err := uuid.Parse(v)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid subject_id"))
			return
		}
		f.SubjectID = &sid
	}
	s.listGrants(w, r, f)
}

func (s *Server) handleRevoke(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	grantID, err := uuid.Parse(r.PathValue("grant_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid grant id"))
		return
	}
	var body struct {
		Reason      string `json:"reason"`
		StopRunning bool   `json:"stop_running"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Reason == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
		return
	}
	grant, err := s.Store.RevokeGrant(r.Context(), grantID, id.SubjectID, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	// Stopping running workloads is a Coder lifecycle action performed by the
	// bridge, not a database edit here; record the intent when requested.
	if body.StopRunning {
		_ = s.Store.AppendAudit(r.Context(), model.AuditEvent{
			Action: "grant.revoke", ActorID: id.SubjectID, SubjectID: &grant.SubjectID,
			ResourceType: "grant", ResourceID: grantID.String(), Decision: "info",
			Reason: "pending_reclaim requested", GrantID: &grantID, OccurredAt: s.now(),
		})
	}
	writeJSON(w, http.StatusOK, grantView(*grant, s.now()))
}

func (s *Server) handleAdminListUsers(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	f := store.SubjectFilter{Query: r.URL.Query().Get("q")}
	f.Limit, f.Cursor = limitCursor(r)
	if v := r.URL.Query().Get("tier"); v != "" {
		t := model.Tier(v)
		f.Tier = &t
	}
	if v := r.URL.Query().Get("status"); v != "" {
		st := model.AccountStatus(v)
		f.Status = &st
	}
	rows, next, err := s.Store.ListSubjects(r.Context(), f)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := make([]map[string]any, 0, len(rows))
	for _, row := range rows {
		home, err := s.Store.GetHome(r.Context(), row.Subject.CoderUserID)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		subject := subjectView(row.Subject)
		subject.AcademicRole = s.academicLabel(r.Context(), subject.CoderUserID)
		out = append(out, map[string]any{
			"subject": subject, "limits": budgetView(row.Budget),
			"usage": usageView(row.Account.Usage), "reserved": usageView(row.Account.Reserved),
			"home": homeView(*home),
		})
	}
	writeJSON(w, http.StatusOK, page(out, next))
}

func (s *Server) adminUserView(w http.ResponseWriter, r *http.Request, uid uuid.UUID) {
	sub, err := s.Store.GetSubject(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	acct, err := s.Store.GetAccount(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	home, err := s.Store.GetHome(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	grants, err := s.Store.GrantsForSubject(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	now := s.now()
	gv := make([]PublicGrant, 0, len(grants))
	for _, g := range grants {
		gv = append(gv, grantView(g, now))
	}
	homePayload := homeView(*home)
	// Admin detail never performs an Agent round trip. It reuses the durable
	// observation keyed by the target user's current Home volume; no record is
	// unavailable/null, not a fabricated zero.
	if d, _ := s.persistedDiskUsage(r.Context(), uid, home.VolumeName, now.UTC()); d != nil {
		homePayload.DiskUsage = d
	} else {
		homePayload.DiskUsage = &PublicDiskUsage{Status: "unavailable", Source: "coder_agent"}
	}
	s.attachStorageLocation(r.Context(), uid, home, &homePayload)
	s.attachHomeUsage(r.Context(), uid, home, &homePayload)
	subject := subjectView(*sub)
	subject.AcademicRole = s.academicLabel(r.Context(), uid)
	writeJSON(w, http.StatusOK, map[string]any{
		"subject": subject, "limits": budgetView(acct.Limits),
		"usage": usageView(acct.Usage), "reserved": usageView(acct.Reserved),
		"home": homePayload, "grants": gv,
	})
}

func (s *Server) handleAdminGetUser(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	s.adminUserView(w, r, uid)
}

type updateUserBody struct {
	Tier   *model.Tier          `json:"tier"`
	Status *model.AccountStatus `json:"status"`
	Limits *model.Budget        `json:"limits"`
	Reason string               `json:"reason"`
}

func (s *Server) handleAdminUpdateUser(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	var body updateUserBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.Reason == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "reason is required"))
		return
	}
	if body.Tier != nil && !body.Tier.Valid() {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid tier"))
		return
	}
	if _, _, err := s.Store.UpdateSubject(r.Context(), uid, id.SubjectID, store.SubjectPatch{
		Tier: body.Tier, Status: body.Status, Budget: body.Limits, Reason: body.Reason,
	}, s.now()); err != nil {
		writeErr(w, r, err)
		return
	}
	s.adminUserView(w, r, uid)
}

func (s *Server) handleAdminGetHome(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	home, err := s.Store.GetHome(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, homeView(*home))
}

func (s *Server) handleAdminProvisionHome(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	var body struct {
		RequestedBytes *int64 `json:"requested_bytes"`
		BackendKind    string `json:"backend_kind"`
	}
	if !readAdminObject(w, r, &body) {
		return
	}
	if s.StudentEnrollment {
		current, err := s.Store.GetHome(r.Context(), uid)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		if current.Status == model.HomeNotConfigured {
			writeErr(w, r, model.NewError(model.CodeConflict, "use student onboarding to provision an initial home").
				WithDetail("reason", "onboarding_required"))
			return
		}
	}
	home, err := s.Store.RequestHomeProvisionKind(r.Context(), uid, id.SubjectID, body.RequestedBytes, body.BackendKind, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, homeView(*home))
}

// A truncated request must never turn into a request for the default disk.
func readAdminObject(w http.ResponseWriter, r *http.Request, dst any) bool {
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
	if err != nil || !strings.HasPrefix(strings.TrimSpace(string(raw)), "{") || decodeStrict(raw, dst) != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request body"))
		return false
	}
	return true
}

func (s *Server) handleAdminAudit(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	f := store.AuditFilter{}
	f.Limit, f.Cursor = limitCursor(r)
	if v := r.URL.Query().Get("actor_id"); v != "" {
		a, err := uuid.Parse(v)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid actor_id"))
			return
		}
		f.ActorID = &a
	}
	if v := r.URL.Query().Get("subject_id"); v != "" {
		a, err := uuid.Parse(v)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid subject_id"))
			return
		}
		f.SubjectID = &a
	}
	for _, v := range r.URL.Query()["action"] {
		f.Actions = append(f.Actions, v)
	}
	if v := r.URL.Query().Get("from"); v != "" {
		t, err := time.Parse(time.RFC3339, v)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid from"))
			return
		}
		f.From = &t
	}
	if v := r.URL.Query().Get("to"); v != "" {
		t, err := time.Parse(time.RFC3339, v)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid to"))
			return
		}
		f.To = &t
	}
	items, next, err := s.Store.ListAudit(r.Context(), f)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.AuditEvent{}
	}
	writeJSON(w, http.StatusOK, page(items, next))
}
