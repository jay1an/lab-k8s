package httpapi

import (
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
	if !readApplication(w, r, &body) {
		return
	}
	from, err1 := time.Parse(time.RFC3339, body.ValidFrom)
	until, err2 := time.Parse(time.RFC3339, body.ValidUntil)
	if err1 != nil || err2 != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "valid_from and valid_until must be RFC3339"))
		return
	}
	if !validDecision(w, r, body.Reason) {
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
	if !readApplication(w, r, &body) || !validDecision(w, r, body.Reason) {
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
		Reason      string     `json:"reason"`
		StopRunning bool       `json:"stop_running"`
		TrainingID  *uuid.UUID `json:"training_id"`
	}
	if !readApplication(w, r, &body) || !validDecision(w, r, body.Reason) {
		return
	}
	if body.StopRunning != (body.TrainingID != nil) || (body.TrainingID != nil && *body.TrainingID == uuid.Nil) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "stop_running requires the confirmed training_id"))
		return
	}
	grant, err := s.Store.RevokeGrant(r.Context(), store.RevokeInput{
		GrantID: grantID, ActorID: id.SubjectID, Reason: body.Reason, StopTrainingID: body.TrainingID, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, grantView(*grant, s.now()))
}

func (s *Server) handleAdminListUsers(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	f := store.SubjectFilter{Query: r.URL.Query().Get("q")}
	f.Limit, f.Cursor = limitCursor(r)
	if r.URL.Query().Has("tier") {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "filter by account status or search by name"))
		return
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
		subject := subjectView(row.Subject)
		subject.AcademicRole = s.labelFor(subject.CoderUserID, row.RegisteredRole)
		out = append(out, map[string]any{
			"subject": subject, "limits": budgetView(row.Account.Limits),
			"usage": usageView(row.Account.Usage), "reserved": usageView(row.Account.Reserved),
			"home": homeView(row.Home),
		})
	}
	writeJSON(w, http.StatusOK, page(out, next))
}

func (s *Server) adminUserView(w http.ResponseWriter, r *http.Request, uid uuid.UUID) {
	details, err := s.Store.AccountDetails(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	revision, err := details.SettingsRevision()
	if err != nil {
		writeErr(w, r, err)
		return
	}
	now := s.now()
	home, acct := &details.Home, &details.Account
	homePayload := homeView(*home)
	// Admin detail never performs an Agent round trip. It reuses the durable
	// observation keyed by the target user's current Home volume; no record is
	// unavailable/null, not a fabricated zero.
	obs, _ := s.Store.LatestHomeDiskObservation(r.Context(), uid, home.VolumeName)
	homePayload.DiskUsage = diskUsageView(obs, now.UTC())
	s.attachStorageLocation(r.Context(), uid, home, &homePayload)
	s.attachHomeUsage(r.Context(), uid, home, &homePayload)
	subject := subjectView(details.Subject)
	subject.AcademicRole = s.labelFor(uid, details.RegisteredRole)
	writeJSON(w, http.StatusOK, map[string]any{
		"subject": subject, "limits": budgetView(acct.Limits), "gpu_access_managed": details.ManagedGPU,
		"training_access": details.TrainingAccess, "settings_revision": revision, "monthly_credits": details.MonthlyCredits, "service_revision": details.ServiceRevision,
		"usage": usageView(acct.Usage), "reserved": usageView(acct.Reserved),
		"home": homePayload, "grants": grantViews(details.Grants, now),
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
	Training         *store.TrainingEdit       `json:"training"`
	ExpectedRevision string                    `json:"expected_revision"`
	Status           *model.AccountStatus      `json:"status"`
	Limits           model.BudgetEdit          `json:"limits"`
	MonthlyCredits   *int                      `json:"monthly_credits"`
	Template         *store.TemplateAssignment `json:"template"`
	Reason           string                    `json:"reason"`
}

// A cached editor uses the former replacement URL and cannot send the
// revision it originally displayed. Never forward or guess that revision.
func (s *Server) handleReplacedMemberEditor(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	writeErr(w, r, model.NewError(model.CodeConflict, "reload member settings before editing").WithDetail("reason", "settings_revision_required"))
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
	if !readStrictObject(w, r, &body, 32<<10) {
		return
	}
	if !validDecision(w, r, body.Reason) {
		return
	}
	if body.Template != nil && body.Template.ApplyGPU && (!s.studentServicesEnabled() || s.StudentPilot != "") {
		writeErr(w, r, model.NewError(model.CodeConflict, "student services unavailable").WithDetail("reason", "disabled"))
		return
	}
	if err := s.Store.UpdateSubject(r.Context(), uid, id.SubjectID, store.SubjectPatch{
		ExpectedRevision: body.ExpectedRevision, Training: body.Training,
		Status: body.Status, Limits: body.Limits, Reason: body.Reason, MonthlyCredits: body.MonthlyCredits, Template: body.Template,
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
	if !readRequestObject(w, r, &body) {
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
