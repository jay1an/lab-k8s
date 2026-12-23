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

// --- W3: read-only admission ------------------------------------------------

func (s *Server) handleDecide(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		APIVersion string `json:"api_version"`
		Kind       string `json:"kind"`
		Subject    struct {
			UserID        uuid.UUID `json:"user_id"`
			Namespace     string    `json:"namespace"`
			WorkspaceID   uuid.UUID `json:"workspace_id"`
			BuildID       uuid.UUID `json:"build_id"`
			ReservationID uuid.UUID `json:"reservation_id"`
			SpecRevision  int64     `json:"spec_revision"`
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
		BuildID: body.Subject.BuildID, ReservationID: body.Subject.ReservationID, SpecRevision: body.Subject.SpecRevision,
		Namespace: body.Subject.Namespace, Pool: body.Request.Pool,
		CPUMillicores: body.Request.CPUMillicores, MemoryBytes: body.Request.MemoryBytes,
		GPUs: body.Request.GPUCount, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if dec.Allow {
		approved := s.PublicVolumeClaims[body.Subject.UserID]
		if approved == nil {
			approved = []string{}
		}
		dec.Constraints.PublicVolumeClaims = approved
		dec.Constraints.Exchange = s.effectiveExchange(dec.Constraints.Exchange)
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
	for i := range ds.Users {
		approved := s.PublicVolumeClaims[ds.Users[i].UserID]
		if approved == nil {
			approved = []string{}
		}
		ds.Users[i].PublicVolumeClaims = approved
		ds.Users[i].Exchange = s.effectiveExchange(ds.Users[i].Exchange)
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"api_version": "lab.internal/v1", "kind": "DesiredState", "version": 1,
		"generated_at": s.now(), "revision": ds.Revision,
		"provisioner": map[string]string{"namespace": s.ProvisionerNamespace, "service_account": s.ProvisionerSA},
		"coder":       map[string]any{"namespace": s.CoderNamespace, "service": s.CoderService, "service_port": s.CoderServicePort},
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
	accepted, rejected, drifts, err := s.Store.RecordObservations(r.Context(), body.Observations)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if rejected == nil {
		rejected = []store.Rejection{}
	}
	if drifts == nil {
		drifts = []store.Drift{}
	}
	writeJSON(w, http.StatusAccepted, map[string]any{
		"accepted": accepted, "rejected": rejected, "drifts": drifts,
	})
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
	if personalImageID != "" && (!s.personalOwnerEnabled(ws.OwnerID) ||
		(s.PersonalImagePilotVersion != uuid.Nil && build.TemplateVersionID != s.PersonalImagePilotVersion)) {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "personal images are disabled for this account").WithDetail("reason", "personal_image_invalid"))
		return
	}
	// The intent is derived server side from the build id, so a client cannot
	// make two different builds share a reservation.
	intent := uuid.NewSHA1(uuid.NameSpaceOID, []byte("lab-policy/build/"+body.BuildID.String()))

	res, decision, err := s.Store.Admit(r.Context(), store.AdmitInput{
		SubjectID: body.CoderUserID, WorkspaceID: body.WorkspaceID, WorkspaceName: ws.Name,
		TemplateID: ws.TemplateID, TemplateVersionID: build.TemplateVersionID, BuildID: body.BuildID,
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
	var personal *model.PersonalImage
	if personalImageID != "" {
		deny := func(msg string) {
			_, _ = s.Store.ReleaseReservation(r.Context(), res.ID, model.ReleaseBuildFailed, s.now())
			writeErr(w, r, model.NewError(model.CodeAccessDenied, "%s", msg).WithDetail("reason", "personal_image_invalid"))
		}
		pid, perr := uuid.Parse(personalImageID)
		if perr != nil {
			deny("personal image id is invalid")
			return
		}
		personal, perr = s.Store.GetPersonalImage(r.Context(), pid)
		if perr != nil || personal == nil || personal.Status != "ready" {
			deny("personal image is not ready")
			return
		}
		if !s.personalInScope(personal) || (personal.OwnerID != body.CoderUserID && personal.Visibility != "public") {
			deny("personal image is not visible to this owner")
			return
		}
		if personal.Pool != res.Pool || !personalDigestRE.MatchString(personal.Digest) ||
			personal.ImageRef != "lab.local/personal@"+personal.Digest {
			deny("personal image does not match the workspace template/pool")
			return
		}
		if personal.Pool == model.PoolCPU && res.Spec.GPUStandard+res.Spec.GPUPremium != 0 {
			deny("CPU personal image cannot request GPU")
			return
		}
		if personal.Pool == model.PoolGPUStandard {
			if res.Spec.GPUStandard+res.Spec.GPUPremium < 1 || res.Spec.GPUTypeID == "" {
				deny("GPU personal image requires a GPU type and card count")
				return
			}
			gt, gerr := s.Store.GetGPUType(r.Context(), res.Spec.GPUTypeID)
			if gerr != nil || gt.Tier != "standard" {
				deny("GPU personal image type does not match its pool")
				return
			}
		}
	}
	// A replay of the same build must use the already persisted binding. A
	// later catalog change must not alter the response, re-freeze a different
	// selector, or release the live reservation.
	existing, _ := s.Store.LatestBinding(r.Context(), body.WorkspaceID)
	replay := existing != nil && existing.BuildID != nil && *existing.BuildID == body.BuildID
	var saved *model.WorkspaceBinding
	if replay {
		saved = existing
	} else {
		var gpuSnapshot *model.GPUType
		if res.Spec.GPUTypeID != "" {
			gt, gerr := s.Store.GetGPUType(r.Context(), res.Spec.GPUTypeID)
			if gerr != nil || !gt.WholeCard || gt.MixedCardNode || len(gt.NodeSelector) == 0 {
				_, _ = s.Store.ReleaseReservation(r.Context(), res.ID, model.ReleaseBuildFailed, s.now())
				writeErr(w, r, model.NewError(model.CodeConflict, "the GPU type has no trusted selector"))
				return
			}
			gpuSnapshot = gt
		}
		binding := model.WorkspaceBinding{
			WorkspaceID: body.WorkspaceID, WorkspaceName: ws.Name, CoderUserID: body.CoderUserID,
			TemplateID: ws.TemplateID, TemplateVersionID: build.TemplateVersionID,
			Namespace: model.NamespaceFor(body.CoderUserID), Pool: res.Pool, Spec: res.Spec,
			ReservationID: res.ID, BuildID: &body.BuildID, SpecRevision: res.SpecRevision,
			RegisteredAt: s.now(),
		}
		if gpuSnapshot != nil {
			binding.GPUNodeSelector = gpuSnapshot.NodeSelector
			binding.GPUVisibleMemoryBytes = gpuSnapshot.VisibleMemoryBytes
			binding.GPUNominalMemoryBytes = gpuSnapshot.NominalMemoryBytes
			binding.GPUWholeCard = gpuSnapshot.WholeCard
			binding.GPUMixedCardNode = gpuSnapshot.MixedCardNode
		}
		saved, err = s.Store.RegisterBindingRevision(r.Context(), binding)
		if err != nil {
			_, _ = s.Store.ReleaseReservation(r.Context(), res.ID, model.ReleaseBuildFailed, s.now())
			writeErr(w, r, err)
			return
		}
	}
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

func (s *Server) handleWorkspaceReleased(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	ws, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	var req store.ReleasedRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if req.WorkspaceID != uuid.Nil && req.WorkspaceID != ws {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "workspace id mismatch in body"))
		return
	}
	req.WorkspaceID = ws
	ok, res, err := s.Store.ReleaseInstance(r.Context(), req, s.now())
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
