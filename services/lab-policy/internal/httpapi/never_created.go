package httpapi

import (
	"encoding/json"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type neverCreatedBody struct {
	store.NeverCreatedReleaseRequest
	Reason string `json:"reason,omitempty"`
}

func (s *Server) handleWorkspaceNeverCreatedReleased(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	ws, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	var body neverCreatedBody
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.WorkspaceID != uuid.Nil && body.WorkspaceID != ws {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "workspace id mismatch in body"))
		return
	}
	body.WorkspaceID = ws
	// The Runtime service token is trusted for the LIST, but the Policy server
	// independently verifies the official build/workspace state.
	if body.ObservedAt.IsZero() || time.Since(body.ObservedAt) < 0 || time.Since(body.ObservedAt) > 10*time.Minute {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "observed_at must be recent"))
		return
	}
	build, err := s.Coder.Build(r.Context(), body.BuildID)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "cannot verify the official build").WithRetryable())
		return
	}
	workspace, err := s.Coder.Workspace(r.Context(), ws)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "cannot verify the official workspace").WithRetryable())
		return
	}
	if workspace.OwnerID != body.CoderUserID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "workspace owner mismatch"))
		return
	}
	terminal := build.Status == "failed" || build.Status == "canceled" ||
		(build.Status == "succeeded" && (build.Transition == "stop" || build.Transition == "delete")) ||
		(build.Status == "succeeded" && build.Transition == "start" && body.WorkspaceTerminated)
	if build.WorkspaceID != ws || !terminal {
		writeErr(w, r, model.NewError(model.CodeConflict, "build is not terminal failed/canceled/stopped"))
		return
	}
	ok, res, err := s.Store.ReleaseNeverCreated(r.Context(), body.NeverCreatedReleaseRequest, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := map[string]any{"released": ok}
	if res != nil {
		out["reservation"] = res
	}
	writeJSON(w, http.StatusOK, out)
}
