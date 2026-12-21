package httpapi

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) maxSingleNodeByType(ctx context.Context, items []model.GPUType) map[string]*int {
	out := map[string]*int{}
	if s.Resources == nil {
		return out
	}
	raw, err := s.Resources.Snapshot(ctx)
	if err != nil {
		return out
	}
	var snap resourceSnapshot
	if json.Unmarshal(raw, &snap) != nil {
		return out
	}
	var presence struct {
		Nodes []struct {
			Name      string                     `json:"name"`
			Allocated map[string]json.RawMessage `json:"allocated"`
		} `json:"nodes"`
	}
	if json.Unmarshal(raw, &presence) != nil {
		return out
	}
	allocKnown := map[string]bool{}
	for _, n := range presence.Nodes {
		allocKnown[n.Name] = isNumber(n.Allocated["gpu_cards"])
	}
	now := s.now().UTC()
	if snap.Sources.Inventory.Status != "fresh" || snap.Sources.Allocations.Status != "fresh" ||
		snap.Sources.Inventory.FreshUntil == nil || snap.Sources.Allocations.FreshUntil == nil ||
		now.After(parseRFC3339(snap.Sources.Inventory.FreshUntil)) || now.After(parseRFC3339(snap.Sources.Allocations.FreshUntil)) {
		return out
	}
	for _, t := range items {
		var best *int
		unknown := false
		for _, n := range snap.Nodes {
			if n.Ready == nil || !*n.Ready || n.Cordoned || n.WorkspaceEligible == nil || !*n.WorkspaceEligible ||
				!n.GPUDevicesComplete || len(n.GPUDevices) == 0 {
				continue
			}
			match := true
			for k, v := range t.NodeSelector {
				if n.Labels[k] != v {
					match = false
					break
				}
			}
			if !match {
				continue
			}
			allType := true
			for _, d := range n.GPUDevices {
				if d.Model == nil || !strings.EqualFold(strings.TrimSpace(*d.Model), strings.TrimSpace(t.ProductName)) ||
					d.MemoryTotalBytes == nil || (*d.MemoryTotalBytes != t.MemoryBytes && *d.MemoryTotalBytes != t.NominalMemoryBytes && *d.MemoryTotalBytes != t.VisibleMemoryBytes) {
					allType = false
					break
				}
			}
			if !allType {
				continue
			}
			if n.Allocated == nil || !allocKnown[n.Name] || n.Allocated.GPUCards < 0 {
				unknown = true
				continue
			}
			free := len(n.GPUDevices) - int(n.Allocated.GPUCards)
			if free < 0 {
				free = 0
			}
			if best == nil || free > *best {
				v := free
				best = &v
			}
		}
		if best != nil && !unknown {
			out[t.TypeID] = best
		}
	}
	return out
}

func parseRFC3339(v *string) time.Time {
	if v == nil {
		return time.Time{}
	}
	t, _ := time.Parse(time.RFC3339, *v)
	return t
}

func (s *Server) handleListGPUTypes(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	items, err := s.Store.ListGPUTypes(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.GPUType{}
	}
	maxNode := s.maxSingleNodeByType(r.Context(), items)
	for i := range items {
		items[i].MaxSingleNode = maxNode[items[i].TypeID]
	}
	tiers := map[string]any{}
	for _, tier := range []string{"standard", "premium"} {
		t := map[string]any{"registered_types": 0, "usable_types": 0, "capacity_known": false, "total": nil, "available": nil}
		var total, available int
		count, usable, unknown := 0, 0, 0
		for _, g := range items {
			if g.Tier != tier {
				continue
			}
			count++
			if !g.Schedulable || !g.WholeCard || !g.NodeSelectorsVerified {
				continue
			}
			usable++
			if g.CapacityKnown && g.Total != nil && g.Available != nil {
				total += *g.Total
				available += *g.Available
			} else {
				unknown++
			}
		}
		t["registered_types"] = count
		t["usable_types"] = usable
		if usable > 0 && unknown == 0 {
			t["capacity_known"] = true
			t["total"] = total
			t["available"] = available
		}
		tiers[tier] = t
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items, "tiers": tiers})
}

func normalizeCreationOptions(env *model.Environment) {
	if env == nil {
		return
	}
	for vi := range env.Versions {
		for oi := range env.Versions[vi].CreationOptions {
			o := &env.Versions[vi].CreationOptions[oi]
			if o.MaxGPUCards == nil && o.Pool == model.PoolGPUStandard && o.TemplateSlug == "lab-gpu-t4" {
				// The published legacy T4 template has a verified single-card option.
				v := 1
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

func (s *Server) handleListMyImageRequests(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	items, err := s.Store.ListImageRequests(r.Context(), &id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.ImageRequest{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

type imageRequestCreate struct {
	Purpose              string               `json:"purpose"`
	BaseEnvironment      string               `json:"base_environment"`
	Packages             []model.ImagePackage `json:"packages"`
	GPURequired          bool                 `json:"gpu_required"`
	NVCCRequired         bool                 `json:"nvcc_required"`
	ReferenceURLs        []string             `json:"reference_urls"`
	RelatedEnvironmentID string               `json:"related_environment_id"`
}

func (s *Server) handleCreateImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	var body imageRequestCreate
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if strings.TrimSpace(body.Purpose) == "" || len(body.Purpose) > 2000 || strings.TrimSpace(body.BaseEnvironment) == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "purpose and base_environment are required"))
		return
	}
	if len(body.Packages) > 100 || len(body.ReferenceURLs) > 10 {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "too many packages or reference URLs"))
		return
	}
	for i := range body.Packages {
		if strings.TrimSpace(body.Packages[i].Name) == "" || len(body.Packages[i].Name) > 200 {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "package name is invalid"))
			return
		}
	}
	for _, raw := range body.ReferenceURLs {
		u, err := url.Parse(raw)
		if err != nil || (u.Scheme != "https" && u.Scheme != "http") || u.Host == "" {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "reference_urls must be valid http(s) URLs"))
			return
		}
	}
	req, err := s.Store.CreateImageRequest(r.Context(), model.ImageRequest{
		RequestID: uuid.New(), RequesterID: id.SubjectID, Purpose: body.Purpose, BaseEnvironment: body.BaseEnvironment,
		Packages: body.Packages, GPURequired: body.GPURequired, NVCCRequired: body.NVCCRequired,
		ReferenceURLs: body.ReferenceURLs, RelatedEnvironmentID: body.RelatedEnvironmentID,
	}, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, req)
}

func (s *Server) handleGetImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	req, err := s.Store.GetImageRequest(r.Context(), rid)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if req.RequesterID != id.SubjectID && !id.IsAdmin {
		writeErr(w, r, store.ErrNotFound)
		return
	}
	writeJSON(w, http.StatusOK, req)
}

func (s *Server) handleCancelImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	req, err := s.Store.CancelImageRequest(r.Context(), rid, id.SubjectID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, req)
}

func (s *Server) handleAdminListImageRequests(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	items, err := s.Store.ListImageRequests(r.Context(), nil)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if items == nil {
		items = []model.ImageRequest{}
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

func (s *Server) handleAdminReviewImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body struct {
		Decision string `json:"decision"`
		Reason   string `json:"reason"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if (body.Decision != "approve" && body.Decision != "reject") || strings.TrimSpace(body.Reason) == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "decision and reason are required"))
		return
	}
	req, err := s.Store.ReviewImageRequest(r.Context(), rid, body.Decision, body.Reason, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, req)
}

func (s *Server) handleAdminProgressImageRequest(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	rid, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid request id"))
		return
	}
	var body struct {
		State     string     `json:"state"`
		Reason    string     `json:"reason"`
		Delivered *uuid.UUID `json:"delivered_environment_version_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	switch body.State {
	case "building", "testing", "available", "failed":
	default:
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid progress state"))
		return
	}
	req, err := s.Store.ProgressImageRequest(r.Context(), rid, body.State, body.Reason, body.Delivered, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, req)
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
			if o.MaxGPUCards != nil && (*o.MaxGPUCards < 0 || *o.MaxGPUCards > 16) {
				return fmt.Errorf("creation option max_gpu_cards out of range")
			}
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
	if (body.Status != "deprecated" && body.Status != "revoked") || strings.TrimSpace(body.Reason) == "" {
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
	environmentIDPattern = mustPattern(`^[a-z][a-z0-9-]{2,63}$`)
	versionLabelPattern  = mustPattern(`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`)
)

func mustPattern(p string) *regexp.Regexp { return regexp.MustCompile(p) }
