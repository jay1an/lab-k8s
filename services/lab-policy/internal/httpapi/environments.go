package httpapi

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"regexp"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

func normalizeCreationOptions(env *model.Environment) {
	if env == nil {
		return
	}
	for vi := range env.Versions {
		for oi := range env.Versions[vi].CreationOptions {
			o := &env.Versions[vi].CreationOptions[oi]
			if v := o.CardLimit(); o.MaxGPUCards == nil && v > 0 {
				o.MaxGPUCards = &v
			}
		}
	}
}

func (s *Server) handleListEnvironments(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	items, err := s.Store.ListEnvironments(r.Context(), false)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.Environment{}
	}
	for i := range items {
		normalizeCreationOptions(&items[i])
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

func (s *Server) handleGetEnvironment(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	env, err := s.Store.GetEnvironment(r.Context(), r.PathValue("environment_id"), id.IsAdmin)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	normalizeCreationOptions(env)
	writeJSON(w, http.StatusOK, env)
}

func (s *Server) handleAdminListEnvironments(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	items, err := s.Store.ListEnvironments(r.Context(), true)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.Environment{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

func (s *Server) handleAdminCreateEnvironment(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	var body struct {
		EnvironmentID string `json:"environment_id"`
		Name          string `json:"name"`
		Series        string `json:"series"`
		Description   string `json:"description"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if !environmentIDPattern.MatchString(body.EnvironmentID) || strings.TrimSpace(body.Name) == "" || len(body.Name) > 200 ||
		(body.Series != "cpu-dev" && body.Series != "cuda-dev" && body.Series != "pytorch-gpu") {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid environment"))
		return
	}
	env, err := s.Store.CreateEnvironment(r.Context(), body.EnvironmentID, body.Name, body.Series, body.Description, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, env)
}

type versionCreate struct {
	VersionLabel           string                 `json:"version_label"`
	ImageRef               string                 `json:"image_ref"`
	PythonVersion          string                 `json:"python_version"`
	CUDAVersion            string                 `json:"cuda_version"`
	PyTorchVersion         string                 `json:"pytorch_version"`
	IDEVersion             string                 `json:"ide_version"`
	AgentVersions          map[string]string      `json:"agent_versions"`
	BuildEvidence          string                 `json:"build_evidence"`
	VerificationEvidence   string                 `json:"verification_evidence"`
	CoderTemplateID        *uuid.UUID             `json:"coder_template_id"`
	CoderTemplateVersionID *uuid.UUID             `json:"coder_template_version_id"`
	CreationOptions        []model.CreationOption `json:"creation_options"`
}

func (s *Server) validateCreationOptions(ctx context.Context, opts []model.CreationOption) error {
	seen := map[string]bool{}
	for _, o := range opts {
		if o.Pool != model.PoolCPU && o.Pool != model.PoolGPUStandard && o.Pool != model.PoolGPUPremium {
			return fmt.Errorf("invalid creation pool")
		}
		if strings.TrimSpace(o.TemplateSlug) == "" || strings.TrimSpace(o.CoderEnvironmentValue) == "" {
			return fmt.Errorf("template slug and coder environment value are required")
		}
		if o.Pool == model.PoolCPU {
			if len(o.GPUTypeIDs) != 0 {
				return fmt.Errorf("CPU creation option must not declare a GPU type")
			}
			if o.MaxGPUCards != nil && *o.MaxGPUCards != 0 {
				return fmt.Errorf("CPU creation option max_gpu_cards must be zero")
			}
		} else {
			if len(o.GPUTypeIDs) == 0 {
				return fmt.Errorf("creation option requires a GPU type")
			}
			if o.MaxGPUCards != nil && (*o.MaxGPUCards < 0 || *o.MaxGPUCards > model.WorkspaceCardLimit) {
				return fmt.Errorf("creation option max_gpu_cards out of range")
			}
		}
		if profile, known := model.InteractiveProfile(o.TemplateSlug); known && !profile.Accepts(o) {
			return fmt.Errorf("creation option does not match the interactive template")
		}
		key := string(o.Pool) + "/" + o.TemplateSlug
		if seen[key] {
			return fmt.Errorf("duplicate creation option")
		}
		seen[key] = true
		for _, typeID := range o.GPUTypeIDs {
			gt, err := s.Store.GetGPUType(ctx, typeID)
			if err != nil || (o.Pool == model.PoolGPUPremium) != (gt.Tier == "premium") {
				return fmt.Errorf("creation option type is not registered in its pool")
			}
		}
	}
	return nil
}

func (s *Server) handleAdminCreateEnvironmentVersion(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	var body versionCreate
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if !versionLabelPattern.MatchString(body.VersionLabel) || strings.Contains(body.ImageRef, ":latest") {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid version label/image reference"))
		return
	}
	if err := s.validateCreationOptions(r.Context(), body.CreationOptions); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "%s", err.Error()))
		return
	}
	envID := r.PathValue("environment_id")
	if _, err := s.Store.GetEnvironment(r.Context(), envID, true); err != nil {
		writeErr(w, r, err)
		return
	}
	v := model.EnvironmentVersion{VersionID: uuid.New(), EnvironmentID: envID, VersionLabel: body.VersionLabel,
		Status: "draft", ImageRef: body.ImageRef, PythonVersion: body.PythonVersion, CUDAVersion: body.CUDAVersion,
		PyTorchVersion: body.PyTorchVersion, IDEVersion: body.IDEVersion, AgentVersions: body.AgentVersions,
		BuildEvidence: body.BuildEvidence, VerificationEvidence: body.VerificationEvidence,
		CoderTemplateID: body.CoderTemplateID, CoderTemplateVersionID: body.CoderTemplateVersionID,
		CreationOptions: body.CreationOptions}
	created, err := s.Store.CreateEnvironmentVersion(r.Context(), envID, v, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, created)
}

func (s *Server) handleAdminPublishEnvironmentVersion(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	vid, err := uuid.Parse(r.PathValue("version_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid version id"))
		return
	}
	envID := r.PathValue("environment_id")
	draft, err := s.Store.GetVersion(r.Context(), envID, vid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	controlled := strings.HasPrefix(draft.ImageRef, "registry.lab.internal/")
	approvedOffline := false
	if !controlled {
		for _, ref := range s.ApprovedOfflineImages {
			if ref == draft.ImageRef {
				approvedOffline = true
				break
			}
		}
	}
	if !controlled && !approvedOffline {
		writeErr(w, r, model.NewError(model.CodeConflict, "publish requires a controlled registry or exactly approved cached image reference"))
		return
	}
	if approvedOffline && len(draft.CreationOptions) == 0 {
		writeErr(w, r, model.NewError(model.CodeConflict, "approved cached image requires creation_options for its environment/template mapping"))
		return
	}
	if draft.CoderTemplateID == nil || draft.CoderTemplateVersionID == nil {
		writeErr(w, r, model.NewError(model.CodeConflict, "publish requires an official Coder template/version"))
		return
	}
	tv, err := s.Coder.TemplateVersion(r.Context(), *draft.CoderTemplateVersionID)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeConflict, "Coder template version does not exist or is not readable"))
		return
	}
	if tv.ID != *draft.CoderTemplateVersionID || tv.TemplateID != *draft.CoderTemplateID {
		writeErr(w, r, model.NewError(model.CodeConflict, "Coder template and version do not belong together"))
		return
	}
	v, err := s.Store.PublishEnvironmentVersion(r.Context(), envID, vid, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, v)
}

func (s *Server) handleAdminSetEnvironmentVersionStatus(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	vid, err := uuid.Parse(r.PathValue("version_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid version id"))
		return
	}
	var body struct {
		Status string `json:"status"`
		Reason string `json:"reason"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if (body.Status != "deprecated" && body.Status != "revoked") || !validText(body.Reason, purposeLimit, true) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "status and reason are required"))
		return
	}
	v, err := s.Store.SetEnvironmentVersionStatus(r.Context(), r.PathValue("environment_id"), vid, body.Status, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, v)
}

var (
	environmentIDPattern = regexp.MustCompile(`^[a-z][a-z0-9-]{2,63}$`)
	versionLabelPattern  = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`)
)
