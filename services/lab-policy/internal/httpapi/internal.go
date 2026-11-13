package httpapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type admitBody struct {
	SubjectID         uuid.UUID    `json:"subject_id"`
	WorkspaceID       uuid.UUID    `json:"workspace_id"`
	WorkspaceName     string       `json:"workspace_name"`
	Transition        string       `json:"transition"`
	TemplateID        uuid.UUID    `json:"template_id"`
	TemplateVersionID uuid.UUID    `json:"template_version_id"`
	Pool              model.PoolID `json:"pool"`
	Spec              model.Spec   `json:"spec"`
	BuildIntentID     uuid.UUID    `json:"build_intent_id"`
	GrantID           *uuid.UUID   `json:"grant_id"`
}

func (s *Server) handleAdmit(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	var body admitBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	// The subject is taken from the signed envelope. A body that disagrees is a
	// forgery attempt, not a request to impersonate.
	if id.SubjectID != uuid.Nil && body.SubjectID != uuid.Nil && body.SubjectID != id.SubjectID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied,
			"the request body subject does not match the signed caller").
			WithDetail("reason", "subject_mismatch"))
		return
	}
	subject := body.SubjectID
	if id.SubjectID != uuid.Nil {
		subject = id.SubjectID
	}
	if subject == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "subject is required"))
		return
	}
	switch body.Transition {
	case "create", "start", "update", "restart":
	default:
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid transition"))
		return
	}
	res, decision, err := s.Store.Admit(r.Context(), store.AdmitInput{
		SubjectID: subject, WorkspaceID: body.WorkspaceID, WorkspaceName: body.WorkspaceName,
		TemplateID: body.TemplateID, TemplateVersionID: body.TemplateVersionID,
		Transition: body.Transition, Spec: body.Spec, BuildIntentID: body.BuildIntentID,
		SourceIP: r.Header.Get("X-Lab-Source-Ip"), Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if !decision.Allow {
		writeErr(w, r, decision.Err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"decision": "allow", "reservation": res, "warnings": decision.Warnings,
	})
}

func (s *Server) handleCommit(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	resID, err := uuid.Parse(r.PathValue("reservation_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid reservation id"))
		return
	}
	var body struct {
		BuildID     uuid.UUID `json:"build_id"`
		WorkspaceID uuid.UUID `json:"workspace_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	res, err := s.Store.CommitReservation(r.Context(), resID, body.BuildID, body.WorkspaceID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleRelease(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	resID, err := uuid.Parse(r.PathValue("reservation_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid reservation id"))
		return
	}
	var body struct {
		Reason model.ReleaseReason `json:"reason"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	if body.Reason == "" {
		body.Reason = model.ReleaseBuildFailed
	}
	res, err := s.Store.ReleaseReservation(r.Context(), resID, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, res)
}

func (s *Server) handleWorkspaceReleased(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	ws, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	var body struct {
		Reason model.ReleaseReason `json:"reason"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	if body.Reason == "" {
		body.Reason = model.ReleaseReclaimed
	}
	res, err := s.Store.ReleaseWorkspace(r.Context(), ws, body.Reason, s.now())
	if err != nil {
		if errors.Is(err, store.ErrNotFound) {
			// Stopping a workspace the policy never admitted is not an error.
			writeJSON(w, http.StatusOK, map[string]any{"released": false})
			return
		}
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"released": true, "reservation": res})
}

func (s *Server) handleUsage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	var body struct {
		Entries []struct {
			WorkspaceID uuid.UUID  `json:"workspace_id"`
			CoderUserID uuid.UUID  `json:"coder_user_id"`
			Namespace   string     `json:"namespace"`
			Spec        model.Spec `json:"spec"`
			Source      string     `json:"source"`
			ObservedAt  time.Time  `json:"observed_at"`
		} `json:"entries"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	entries := make([]store.UsageEntry, 0, len(body.Entries))
	for _, e := range body.Entries {
		entries = append(entries, store.UsageEntry{
			WorkspaceID: e.WorkspaceID, CoderUserID: e.CoderUserID, Namespace: e.Namespace,
			Spec: e.Spec, Source: e.Source, ObservedAt: e.ObservedAt,
		})
	}
	accepted, drifts, err := s.Store.ReportUsage(r.Context(), entries)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, map[string]any{
		"accepted": accepted, "rejected": len(entries) - accepted, "drifts": drifts,
	})
}

func (s *Server) handleRegisterBinding(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	var b model.WorkspaceBinding
	if err := json.NewDecoder(r.Body).Decode(&b); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	out, err := s.Store.RegisterBinding(r.Context(), store.RegisterBindingInput{
		WorkspaceID: b.WorkspaceID, WorkspaceName: b.WorkspaceName, SubjectID: b.CoderUserID,
		TemplateID: b.TemplateID, TemplateVersionID: b.TemplateVersionID, Namespace: b.Namespace,
		Pool: b.Pool, Spec: b.Spec, ReservationID: b.ReservationID, BuildID: b.BuildID, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, out)
}

func (s *Server) handleGetBinding(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	ws, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	b, err := s.Store.GetBinding(r.Context(), ws)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, b)
}

func (s *Server) handleSnapshot(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	snap, err := s.Store.Snapshot(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, snap)
}

func (s *Server) handleNamespaceDesired(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	d, err := s.Store.NamespaceDesired(r.Context(), uid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, d)
}
