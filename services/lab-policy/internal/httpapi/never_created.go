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
	if body.Pods == nil || body.Controllers == nil || body.Jobs == nil || !body.ListComplete ||
		len(*body.Pods) != 0 || len(*body.Controllers) != 0 || len(*body.Jobs) != 0 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed,
			"explicit complete empty pod/controller/job lists are required").
			WithDetail("reason", "incomplete_never_created_evidence"))
		return
	}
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
	workspace, err := s.Coder.WorkspaceIncludingDeleted(r.Context(), ws)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "cannot verify the official workspace").WithRetryable())
		return
	}
	if workspace.OwnerID != body.CoderUserID {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "workspace owner mismatch"))
		return
	}
	latest := workspace.LatestBuild
	if latest == nil || latest.ID == uuid.Nil || latest.Job.Status != "succeeded" ||
		(latest.Transition != "stop" && latest.Transition != "delete") ||
		(latest.Status != "stopped" && latest.Status != "deleted" && latest.Status != "failed") {
		writeErr(w, r, model.NewError(model.CodeConflict,
			"the latest official build is not a successful stop/delete"))
		return
	}
	if latest.WorkspaceID != uuid.Nil && latest.WorkspaceID != ws {
		writeErr(w, r, model.NewError(model.CodeConflict, "latest build belongs to another workspace"))
		return
	}
	if build.WorkspaceID != ws || (build.WorkspaceOwnerID != uuid.Nil && build.WorkspaceOwnerID != body.CoderUserID) {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "build does not match the workspace/owner"))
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
