package httpapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/params"
	"lab.internal/lab-policy/internal/store"
)

// --- W3: read-only admission ------------------------------------------------

func (s *Server) handleDecide(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		APIVersion string `json:"api_version"`
		Kind       string `json:"kind"`
		Subject    struct {
			UserID      uuid.UUID `json:"user_id"`
			Namespace   string    `json:"namespace"`
			WorkspaceID uuid.UUID `json:"workspace_id"`
		} `json:"subject"`
		Request struct {
			UID                   string       `json:"uid"`
			Operation             string       `json:"operation"`
			Kind                  string       `json:"kind"`
			Name                  string       `json:"name"`
			Pool                  model.PoolID `json:"pool"`
			CPUMillicores         int64        `json:"cpu_millicores"`
			MemoryBytes           int64        `json:"memory_bytes"`
			EphemeralStorageBytes int64        `json:"ephemeral_storage_bytes"`
			GPUCount              int          `json:"gpu_count"`
		} `json:"request"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.Subject.UserID == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "subject.user_id is required"))
		return
	}
	dec, err := s.Store.Decide(r.Context(), store.DecideInput{
		SubjectID: body.Subject.UserID, WorkspaceID: body.Subject.WorkspaceID,
		Namespace: body.Subject.Namespace, Pool: body.Request.Pool,
		CPUMillicores: body.Request.CPUMillicores, MemoryBytes: body.Request.MemoryBytes,
		GPUs: body.Request.GPUCount, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	resp := map[string]any{
		"allow": dec.Allow, "decision_id": dec.DecisionID.String(),
		"constraints": dec.Constraints,
	}
	if !dec.Allow {
		resp["code"] = dec.Code
		resp["reason"] = dec.Reason
	}
	writeJSON(w, http.StatusOK, resp)
}

// --- W3: desired state and namespace status ---------------------------------

func (s *Server) handleDesiredState(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	ds, err := s.Store.DesiredStateSnapshot(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"api_version": "lab.internal/v1", "kind": "DesiredState", "version": 1,
		"generated_at": s.now(), "revision": ds.Revision,
		"provisioner": map[string]string{"namespace": "lab-coder-pilot", "service_account": "coder"},
		"coder":       map[string]any{"namespace": "lab-coder-pilot", "service_port": 18443},
		"users":       ds.Users,
	})
}

func (s *Server) handleNamespaceStatus(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		Statuses []model.NamespaceStatusRow `json:"statuses"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	accepted, rejected := 0, 0
	for _, st := range body.Statuses {
		if st.CoderUserID == uuid.Nil || st.Namespace != model.NamespaceFor(st.CoderUserID) {
			rejected++
			continue
		}
		if err := s.Store.UpsertNamespaceStatus(r.Context(), st, s.now()); err != nil {
			returnErr := err
			writeErr(w, r, returnErr)
			return
		}
		accepted++
	}
	writeJSON(w, http.StatusAccepted, map[string]any{"accepted": accepted, "rejected": rejected})
}

func (s *Server) handleObservations(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		Observations []store.Observation `json:"observations"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	drifts, err := s.Store.RecordObservations(r.Context(), body.Observations)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if drifts == nil {
		drifts = []store.Drift{}
	}
	writeJSON(w, http.StatusAccepted, map[string]any{"accepted": len(body.Observations), "drifts": drifts})
}

// --- provisioner helper: admit and bind -------------------------------------

type admitBody struct {
	APIVersion        string       `json:"api_version"`
	Kind              string       `json:"kind"`
	CoderUserID       uuid.UUID    `json:"coder_user_id"`
	WorkspaceID       uuid.UUID    `json:"workspace_id"`
	WorkspaceName     string       `json:"workspace_name"`
	TemplateID        uuid.UUID    `json:"template_id"`
	TemplateVersionID uuid.UUID    `json:"template_version_id"`
	BuildID           uuid.UUID    `json:"build_id"`
	BuildIntent       string       `json:"build_intent"`
	Transition        string       `json:"transition"`
	Pool              model.PoolID `json:"pool"`
	Spec              model.Spec   `json:"spec"`
}

func (s *Server) handleAdmit(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body admitBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.CoderUserID == uuid.Nil || body.WorkspaceID == uuid.Nil || body.BuildID == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "subject, workspace and build are required"))
		return
	}
	// Cross-check with the official Coder API. The helper is a provisioner, but
	// the authoritative owner/template/version come from Coder, not from it.
	build, err := s.Coder.Build(r.Context(), body.BuildID)
	if err != nil {
		s.coderFailure(w, r, err)
		return
	}
	if build.WorkspaceID != body.WorkspaceID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the build does not belong to this workspace").
			WithDetail("reason", "build_workspace_mismatch"))
		return
	}
	if body.TemplateVersionID != uuid.Nil && build.TemplateVersionID != body.TemplateVersionID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the build uses a different template version").
			WithDetail("reason", "template_version_mismatch"))
		return
	}
	ws, err := s.Coder.Workspace(r.Context(), body.WorkspaceID)
	if err != nil {
		s.coderFailure(w, r, err)
		return
	}
	if ws.OwnerID != body.CoderUserID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the workspace owner does not match the subject").
			WithDetail("reason", "owner_mismatch"))
		return
	}
	if body.TemplateID != uuid.Nil && ws.TemplateID != body.TemplateID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the workspace template does not match").
			WithDetail("reason", "template_mismatch"))
		return
	}
	// The spec comes from the parameters Coder will apply, never from the helper.
	cparams, err := s.Coder.BuildParameters(r.Context(), body.BuildID)
	if err != nil {
		s.coderFailure(w, r, err)
		return
	}
	pairs := make([]struct{ Name, Value string }, 0, len(cparams))
	for _, p := range cparams {
		pairs = append(pairs, struct{ Name, Value string }{p.Name, p.Value})
	}
	spec, err := params.Spec(pairs)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "%s", err.Error()).
			WithDetail("reason", "unparseable_parameters"))
		return
	}
	// The intent is derived server side from the build id, so a client cannot
	// make two different builds share a reservation.
	intent := uuid.NewSHA1(uuid.NameSpaceOID, []byte("lab-policy/build/"+body.BuildID.String()))

	res, decision, err := s.Store.Admit(r.Context(), store.AdmitInput{
		SubjectID: body.CoderUserID, WorkspaceID: body.WorkspaceID, WorkspaceName: ws.Name,
		TemplateID: ws.TemplateID, TemplateVersionID: build.TemplateVersionID,
		Transition: normalizeTransition(body.Transition, build.Transition), Spec: spec,
		BuildIntentID: intent, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if !decision.Allow {
		writeErr(w, r, decision.Err)
		return
	}
	// Persist the trusted binding before the template may create anything. A
	// post-create binding alone would leave a window where Pods have no
	// provenance, so a failure here denies the build.
	binding := model.WorkspaceBinding{
		WorkspaceID: body.WorkspaceID, WorkspaceName: ws.Name, CoderUserID: body.CoderUserID,
		TemplateID: ws.TemplateID, TemplateVersionID: build.TemplateVersionID,
		Namespace: model.NamespaceFor(body.CoderUserID), Pool: res.Pool, Spec: res.Spec,
		ReservationID: res.ID, BuildID: &body.BuildID, RegisteredAt: s.now(),
	}
	saved, err := s.Store.RegisterBindingRevision(r.Context(), binding)
	if err != nil {
		_, _ = s.Store.ReleaseReservation(r.Context(), res.ID, model.ReleaseBuildFailed, s.now())
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"allow": true, "reservation": res, "spec_revision": saved.SpecRevision,
		"warnings": decision.Warnings,
	})
}

func normalizeTransition(requested, actual string) string {
	for _, v := range []string{"create", "start", "update", "restart"} {
		if requested == v {
			return requested
		}
	}
	switch actual {
	case "start":
		return "start"
	case "stop":
		return "stop"
	case "delete":
		return "delete"
	default:
		return "update"
	}
}

func (s *Server) coderFailure(w http.ResponseWriter, r *http.Request, err error) {
	switch {
	case errors.Is(err, coder.ErrNotFound):
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "Coder does not know this object").
			WithDetail("reason", "coder_not_found"))
	case errors.Is(err, coder.ErrUnauthorized):
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the Coder credential was rejected").
			WithDetail("reason", "coder_unauthorized"))
	default:
		writeErr(w, r, model.NewError(model.CodeUnavailable,
			"the Coder API is unavailable").WithRetryable())
	}
}

func (s *Server) handleRegisterBinding(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	wsID, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	var in model.WorkspaceBinding
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	in.WorkspaceID = wsID
	if in.CoderUserID == uuid.Nil || in.BuildID == nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "coder_user_id and build_id are required"))
		return
	}
	// Verify against Coder, not against the caller's claim.
	ws, err := s.Coder.Workspace(r.Context(), wsID)
	if err != nil {
		s.coderFailure(w, r, err)
		return
	}
	if ws.OwnerID != in.CoderUserID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the workspace owner does not match").
			WithDetail("reason", "owner_mismatch"))
		return
	}
	build, err := s.Coder.Build(r.Context(), *in.BuildID)
	if err != nil {
		s.coderFailure(w, r, err)
		return
	}
	if build.WorkspaceID != wsID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "the build does not belong to this workspace").
			WithDetail("reason", "build_workspace_mismatch"))
		return
	}
	in.TemplateID = ws.TemplateID
	in.TemplateVersionID = build.TemplateVersionID
	in.RegisteredAt = s.now()
	out, err := s.Store.RegisterBindingRevision(r.Context(), in)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, out)
}

// --- W1: storage tasks ------------------------------------------------------

func (s *Server) handleClaimTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		WorkerID    string `json:"worker_id"`
		WaitSeconds int    `json:"wait_seconds"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	task, err := s.Store.ClaimStorageTask(r.Context(), body.WorkerID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if task == nil {
		writeJSON(w, http.StatusOK, map[string]any{
			"api_version": "lab.internal/v1", "kind": "StorageTask", "task": nil,
		})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"api_version": "lab.internal/v1", "kind": "StorageTask", "task": task,
	})
}

func (s *Server) handleReportTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	taskID, err := uuid.Parse(r.PathValue("task_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid task id"))
		return
	}
	var rep model.StorageTaskReport
	if err := json.NewDecoder(r.Body).Decode(&rep); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	home, err := s.Store.ReportStorageTask(r.Context(), taskID, rep, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, home)
}

func (s *Server) handleWorkspaceReleased(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	ws, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	var body struct {
		Reason     model.ReleaseReason `json:"reason"`
		ObservedAt *time.Time          `json:"observed_at"`
		ObjectUID  string              `json:"object_uid"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	if body.Reason == "" {
		body.Reason = model.ReleaseReclaimed
	}
	res, err := s.Store.ReleaseWorkspace(r.Context(), ws, body.Reason, body.ObjectUID, s.now())
	if err != nil {
		if errors.Is(err, store.ErrNotFound) {
			writeJSON(w, http.StatusOK, map[string]any{"released": false})
			return
		}
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"released": true, "reservation": res})
}
