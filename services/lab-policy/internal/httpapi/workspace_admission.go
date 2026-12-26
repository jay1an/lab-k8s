package httpapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/params"
	"lab.internal/lab-policy/internal/store"
)

// The provisioner supplies IDs. Coder confirms ownership and build parameters.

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
	personalImageID := ""
	for _, p := range cparams {
		pairs = append(pairs, struct{ Name, Value string }{p.Name, p.Value})
		if p.Name == "personal_image_id" {
			personalImageID = strings.TrimSpace(p.Value)
		}
	}
	spec, err := params.Spec(pairs)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "%s", err.Error()).
			WithDetail("reason", "unparseable_parameters"))
		return
	}

	var image *store.WorkspaceImage
	if personalImageID != "" {
		if !s.personalOwnerEnabled(ws.OwnerID) ||
			(s.PersonalImagePilotVersion != uuid.Nil && build.TemplateVersionID != s.PersonalImagePilotVersion) {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled for this account").WithDetail("reason", "personal_image_invalid"))
			return
		}
		selected, parseErr := uuid.Parse(personalImageID)
		if parseErr != nil {
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal image id is invalid").WithDetail("reason", "personal_image_invalid"))
			return
		}
		image = &store.WorkspaceImage{ID: selected, InScope: s.personalInScope}
	}
	// The intent is derived server side from the build id, so a client cannot
	// make two different builds share a reservation.
	intent := uuid.NewSHA1(uuid.NameSpaceOID, []byte("lab-policy/build/"+body.BuildID.String()))

	admitted, decision, err := s.Store.AdmitWorkspace(r.Context(), store.AdmitInput{
		SubjectID: body.CoderUserID, WorkspaceID: body.WorkspaceID, WorkspaceName: ws.Name,
		TemplateID: ws.TemplateID, TemplateVersionID: build.TemplateVersionID, BuildID: body.BuildID,
		Transition: normalizeTransition(body.Transition, build.Transition), Spec: spec,
		BuildIntentID: intent, Now: s.now(),
	}, image)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if !decision.Allow {
		writeErr(w, r, decision.Err)
		return
	}
	res, saved, personal := admitted.Reservation, admitted.Binding, admitted.Image
	home, err := s.Store.GetHome(r.Context(), body.CoderUserID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	var ssd any
	if space, serr := s.Store.GetSSDSpace(r.Context(), body.CoderUserID); serr == nil && space.Status == "READY" {
		if backend, berr := s.Store.SSDBackendForSpace(r.Context(), space.SpaceID); berr == nil {
			ssd = map[string]any{"space_id": space.SpaceID, "owner_id": space.OwnerID,
				"status": space.Status, "claim": space.Claim, "pv": space.PVName,
				"namespace": space.Namespace, "nfs_server": backend.NFSServer, "nfs_path": space.StoragePath,
				"uid": space.UID, "gid": space.GID, "project_id": space.ProjectID,
				"desired_bytes": space.DesiredBytes, "effective_bytes": space.EffectiveBytes,
				"revision": space.Revision}
		}
	}
	var gpu any
	if saved.Spec.GPUTypeID != "" {
		gpu = map[string]any{"type_id": saved.Spec.GPUTypeID,
			"count":         saved.Spec.GPUStandard + saved.Spec.GPUPremium,
			"node_selector": saved.GPUNodeSelector, "visible_memory_bytes": saved.GPUVisibleMemoryBytes,
			"nominal_memory_bytes": saved.GPUNominalMemoryBytes, "whole_card": saved.GPUWholeCard,
			"mixed_card_node": saved.GPUMixedCardNode}
	}
	exchange, err := s.exchangeProjectionForUser(r.Context(), body.CoderUserID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	personalRef, personalJupyter := "", false
	if personal != nil {
		personalRef, personalJupyter = personal.ImageRef, personal.Jupyter
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"allow": true, "reservation": res, "spec_revision": saved.SpecRevision, "gpu": gpu, "ssd": ssd,
		"build_id": body.BuildID, "namespace": model.NamespaceFor(body.CoderUserID),
		"home_claim": model.HomeClaim(body.CoderUserID), "home_volume": home.VolumeName,
		"uid": home.UID, "gid": home.GID, "warnings": decision.Warnings, "exchange": exchange,
		"personal_image_id": personalImageID, "personal_image_ref": personalRef, "personal_image_jupyter": personalJupyter,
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
