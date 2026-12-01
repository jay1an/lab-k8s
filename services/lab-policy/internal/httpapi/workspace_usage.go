package httpapi

import (
	"context"
	"encoding/json"
	"math"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

type usageSpec struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
}
type usageCPU struct {
	Status       string   `json:"status"`
	LimitVCPU    *float64 `json:"limit_vcpu"`
	UsageVCPU    *float64 `json:"usage_vcpu"`
	UsagePercent *float64 `json:"usage_percent_of_limit"`
}
type usageMemory struct {
	Status             string `json:"status"`
	LimitBytes         *int64 `json:"limit_bytes"`
	UsedBytes          *int64 `json:"used_bytes"`
	UsageIncludesCache bool   `json:"usage_includes_cache"`
}
type usageGPU struct {
	Status             string   `json:"status"`
	UUID               string   `json:"uuid"`
	Model              string   `json:"model"`
	MemoryTotalBytes   *int64   `json:"memory_total_bytes"`
	MemoryUsedBytes    *int64   `json:"memory_used_bytes"`
	UtilizationPercent *float64 `json:"utilization_percent"`
}
type usageDisk struct {
	Status         string  `json:"status"`
	Path           *string `json:"path"`
	Volume         *string `json:"volume"`
	TotalBytes     *int64  `json:"total_bytes"`
	UsedBytes      *int64  `json:"used_bytes"`
	AvailableBytes *int64  `json:"available_bytes"`
}
type workspaceUsageResponse struct {
	WorkspaceID uuid.UUID   `json:"workspace_id"`
	BuildID     *uuid.UUID  `json:"build_id"`
	AgentID     *uuid.UUID  `json:"agent_id"`
	Status      string      `json:"status"`
	CollectedAt *string     `json:"collected_at"`
	Source      string      `json:"source"`
	Spec        *usageSpec  `json:"spec"`
	CPU         usageCPU    `json:"cpu"`
	Memory      usageMemory `json:"memory"`
	GPUs        []usageGPU  `json:"gpus"`
	GPUsStatus  string      `json:"gpus_status"`
	Disk        usageDisk   `json:"disk"`
}

type runtimeMetadata struct {
	SchemaVersion int    `json:"schema_version"`
	OwnerID       string `json:"owner_id"`
	WorkspaceID   string `json:"workspace_id"`
	CPU           struct {
		Status       string   `json:"status"`
		LimitVCPU    *float64 `json:"limit_vcpu"`
		UsageVCPU    *float64 `json:"usage_vcpu"`
		UsagePercent *float64 `json:"usage_percent_of_limit"`
	} `json:"cpu"`
	Memory struct {
		Status        string `json:"status"`
		LimitBytes    *int64 `json:"limit_bytes"`
		UsedBytes     *int64 `json:"used_bytes"`
		IncludesCache *bool  `json:"includes_cache"`
	} `json:"memory"`
	GPUsStatus string     `json:"gpus_status"`
	GPUs       []usageGPU `json:"gpus"`
	Disk       struct {
		Status         string  `json:"status"`
		Path           *string `json:"path"`
		Volume         *string `json:"volume"`
		TotalBytes     *int64  `json:"total_bytes"`
		UsedBytes      *int64  `json:"used_bytes"`
		AvailableBytes *int64  `json:"available_bytes"`
	} `json:"disk"`
}

func (s *Server) handleWorkspaceUsage(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	wsID, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "workspace not found"))
		return
	}
	binding, err := s.Store.LatestBinding(r.Context(), wsID)
	if err != nil || binding == nil || binding.CoderUserID != id.SubjectID {
		writeErr(w, r, model.NewError(model.CodeNotFound, "workspace not found"))
		return
	}
	if s.Workspaces == nil {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "coder access is not configured"))
		return
	}
	info, ok := s.Workspaces.(WorkspaceBuildInfoReader)
	if !ok {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "workspace build reader is not configured"))
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
	defer cancel()
	buildID, templateVersion, _, err := info.WorkspaceBuildInfoOwn(ctx, id.SubjectID, wsID)
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeNotFound, "workspace not found"))
		return
	}
	resp := workspaceUsageResponse{WorkspaceID: wsID, Source: "coder_agent",
		Status: "unavailable", CPU: usageCPU{Status: "unavailable"}, Memory: usageMemory{Status: "unavailable", UsageIncludesCache: true},
		Disk: usageDisk{Status: "unavailable"}, GPUs: []usageGPU{}, GPUsStatus: "unavailable"}
	if buildID == uuid.Nil {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	build := buildID
	resp.BuildID = &build
	if binding.BuildID != nil && *binding.BuildID == buildID && binding.TemplateVersionID == templateVersion {
		resp.Spec = &usageSpec{CPUMillicores: binding.Spec.CPUMillicores, MemoryBytes: binding.Spec.MemoryBytes}
	}
	meta, ok := s.Workspaces.(AgentMetadataReader)
	if !ok {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	raw, err := meta.AgentMetadataOwn(ctx, id.SubjectID, wsID)
	if err != nil {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	var outer struct {
		BuildID string `json:"build_id"`
		AgentID string `json:"agent_id"`
	}
	_ = json.Unmarshal(raw, &outer)
	aid, err := uuid.Parse(outer.AgentID)
	if err != nil {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	resp.AgentID = &aid
	if outer.BuildID != buildID.String() {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	value, collected, found := findAgentMetadata(raw, "workspace_runtime_v1")
	if !found {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	var m runtimeMetadata
	if json.Unmarshal([]byte(value), &m) != nil || m.SchemaVersion != 1 || m.OwnerID != id.SubjectID.String() || m.WorkspaceID != wsID.String() {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	at, err := time.Parse(time.RFC3339, collected)
	if err != nil || at.After(s.now().UTC().Add(2*time.Minute)) {
		writeJSON(w, http.StatusOK, resp)
		return
	}
	status := "fresh"
	if s.now().UTC().Sub(at) > 120*time.Second {
		status = "stale"
	}
	observed := at.UTC().Format(time.RFC3339)
	resp.Status, resp.CollectedAt = status, &observed
	validNumber := func(v *float64, max float64) bool {
		return v != nil && !math.IsNaN(*v) && !math.IsInf(*v, 0) && *v >= 0 && *v <= max
	}
	subFresh := func(st string) bool { return st == "fresh" || st == "stale" }
	ageStale := status == "stale"
	effective := func(src string) string {
		if src != "fresh" && src != "stale" {
			return "unavailable"
		}
		if src == "stale" || ageStale {
			return "stale"
		}
		return "fresh"
	}
	if subFresh(m.CPU.Status) && validNumber(m.CPU.LimitVCPU, 1e6) && *m.CPU.LimitVCPU > 0 &&
		validNumber(m.CPU.UsageVCPU, 1e6) && validNumber(m.CPU.UsagePercent, 100) &&
		*m.CPU.UsageVCPU <= *m.CPU.LimitVCPU && *m.CPU.UsagePercent <= 100 {
		resp.CPU = usageCPU{Status: effective(m.CPU.Status), LimitVCPU: m.CPU.LimitVCPU, UsageVCPU: m.CPU.UsageVCPU, UsagePercent: m.CPU.UsagePercent}
	} else {
		resp.CPU = usageCPU{Status: "unavailable"}
	}
	if subFresh(m.Memory.Status) && m.Memory.LimitBytes != nil && m.Memory.UsedBytes != nil && *m.Memory.LimitBytes > 0 &&
		*m.Memory.UsedBytes >= 0 && *m.Memory.UsedBytes <= *m.Memory.LimitBytes &&
		*m.Memory.LimitBytes <= 9007199254740991 && *m.Memory.UsedBytes <= 9007199254740991 {
		includes := true
		if m.Memory.IncludesCache != nil {
			includes = *m.Memory.IncludesCache
		}
		resp.Memory = usageMemory{Status: effective(m.Memory.Status), LimitBytes: m.Memory.LimitBytes, UsedBytes: m.Memory.UsedBytes, UsageIncludesCache: includes}
	} else {
		resp.Memory = usageMemory{Status: "unavailable", UsageIncludesCache: true}
	}
	gs := m.GPUsStatus
	switch gs {
	case "none":
		if len(m.GPUs) != 0 {
			resp.GPUsStatus = "unavailable"
			resp.GPUs = []usageGPU{}
		} else {
			resp.GPUsStatus = "none"
		}
	case "fresh", "stale":
		if len(m.GPUs) == 0 {
			resp.GPUsStatus = "unavailable"
			resp.GPUs = []usageGPU{}
			break
		}
		rows := make([]usageGPU, 0, len(m.GPUs))
		valid := true
		for _, g := range m.GPUs {
			st := g.Status
			if st == "" {
				st = gs
			}
			if !subFresh(st) || g.UUID == "" || g.Model == "" || g.MemoryTotalBytes == nil || g.MemoryUsedBytes == nil || g.UtilizationPercent == nil ||
				*g.MemoryTotalBytes < 0 || *g.MemoryUsedBytes < 0 || *g.MemoryUsedBytes > *g.MemoryTotalBytes ||
				*g.MemoryTotalBytes > 9007199254740991 || !validNumber(g.UtilizationPercent, 100) {
				valid = false
				break
			}
			g.Status = effective(st)
			rows = append(rows, g)
		}
		if !valid {
			resp.GPUsStatus = "unavailable"
			resp.GPUs = []usageGPU{}
		} else {
			resp.GPUsStatus = effective(gs)
			resp.GPUs = rows
		}
	default:
		resp.GPUsStatus = "unavailable"
		resp.GPUs = []usageGPU{}
	}
	if subFresh(m.Disk.Status) && m.Disk.TotalBytes != nil && m.Disk.UsedBytes != nil && m.Disk.AvailableBytes != nil &&
		*m.Disk.TotalBytes > 0 && *m.Disk.UsedBytes >= 0 && *m.Disk.AvailableBytes >= 0 &&
		*m.Disk.UsedBytes <= *m.Disk.TotalBytes && *m.Disk.AvailableBytes <= *m.Disk.TotalBytes &&
		*m.Disk.UsedBytes+*m.Disk.AvailableBytes <= *m.Disk.TotalBytes &&
		*m.Disk.TotalBytes <= 9007199254740991 && m.Disk.Path != nil && *m.Disk.Path != "" && m.Disk.Volume != nil && *m.Disk.Volume != "" {
		resp.Disk = usageDisk{Status: effective(m.Disk.Status), Path: m.Disk.Path, Volume: m.Disk.Volume, TotalBytes: m.Disk.TotalBytes, UsedBytes: m.Disk.UsedBytes, AvailableBytes: m.Disk.AvailableBytes}
	} else {
		resp.Disk = usageDisk{Status: "unavailable"}
	}
	writeJSON(w, http.StatusOK, resp)
}
