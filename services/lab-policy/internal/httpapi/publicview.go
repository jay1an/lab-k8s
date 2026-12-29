package httpapi

import (
	"encoding/json"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// The public API must not leak the database layout. These DTOs are the frozen
// portal-public.v1.1 shapes; nullable fields stay nullable instead of being
// flattened to zero.

type PublicMeta struct {
	Service         string `json:"service"`
	ContractVersion string `json:"contract_version"`
	PolicyVersion   string `json:"policy_version"`
}

type PublicSubject struct {
	AcademicRole string              `json:"academic_role,omitempty"`
	CoderUserID  uuid.UUID           `json:"coder_user_id"`
	Username     string              `json:"username"`
	DisplayName  string              `json:"display_name,omitempty"`
	Tier         model.Tier          `json:"tier"`
	IsAdmin      bool                `json:"is_admin"`
	Status       model.AccountStatus `json:"status"`
}

type PublicBudget struct {
	CPUMillicores *int64 `json:"cpu_millicores"`
	MemoryBytes   *int64 `json:"memory_bytes"`
	GPUStandard   *int   `json:"gpu_standard"`
	GPUPremium    *int   `json:"gpu_premium"`
	MaxWorkspaces *int   `json:"max_workspaces"`
	ScratchBytes  *int64 `json:"scratch_bytes"`
	HomeBytes     *int64 `json:"home_bytes"`
}

type PublicUsage struct {
	CPUMillicores *int64 `json:"cpu_millicores"`
	MemoryBytes   *int64 `json:"memory_bytes"`
	GPUStandard   *int64 `json:"gpu_standard"`
	GPUPremium    *int64 `json:"gpu_premium"`
	Workspaces    *int64 `json:"workspaces"`
	ScratchBytes  *int64 `json:"scratch_bytes"`
	HomeBytes     *int64 `json:"home_bytes"`
}

type PublicUsageView struct {
	Limits      PublicBudget `json:"limits"`
	Usage       PublicUsage  `json:"usage"`
	Reserved    PublicUsage  `json:"reserved"`
	Effective   PublicUsage  `json:"effective"`
	UsageSource string       `json:"usage_source"`
	OverBudget  bool         `json:"over_budget"`
	ObservedAt  *time.Time   `json:"observed_at,omitempty"`
}

type PublicGrantSpec struct {
	Pool          model.PoolID `json:"pool"`
	GPUTier       string       `json:"gpu_tier,omitempty"`
	GPUScope      string       `json:"gpu_scope,omitempty"`
	MaxSpec       model.Spec   `json:"max_spec"`
	MaxUses       int          `json:"max_uses"`
	MaxConcurrent int          `json:"max_concurrent"`
}

type PublicGrant struct {
	ActiveTrainingID *uuid.UUID `json:"active_training_id,omitempty"`

	RunSeconds   int              `json:"run_seconds,omitempty"`
	RunDeadline  *time.Time       `json:"run_deadline,omitempty"`
	DispatchedAt *time.Time       `json:"dispatched_at,omitempty"`
	ID           uuid.UUID        `json:"id"`
	SubjectID    uuid.UUID        `json:"subject_id"`
	RequestID    uuid.UUID        `json:"request_id"`
	Spec         PublicGrantSpec  `json:"spec"`
	State        model.GrantState `json:"state"`
	ValidFrom    time.Time        `json:"valid_from"`
	ValidUntil   time.Time        `json:"valid_until"`
	UsesConsumed int              `json:"uses_consumed"`
	WorkspaceID  *uuid.UUID       `json:"workspace_id"`
	RevokedAt    *time.Time       `json:"revoked_at"`
	RevokeReason string           `json:"revoke_reason,omitempty"`
	CreatedBy    *uuid.UUID       `json:"created_by"`
	CreatedAt    time.Time        `json:"created_at"`
}

type PublicHomeQuota struct {
	Configured      bool    `json:"configured"`
	HardLimitBytes  *int64  `json:"hard_limit_bytes"`
	UsedBytes       *int64  `json:"used_bytes"`
	RequestedBytes  *int64  `json:"requested_bytes,omitempty"`
	Enforce         string  `json:"enforce"`
	UsageStatus     string  `json:"usage_status,omitempty"`
	UsageObservedAt *string `json:"usage_observed_at,omitempty"`
	UsageSource     string  `json:"usage_source,omitempty"`
}

type PublicStorageNode struct {
	Name     string `json:"name"`
	DiskPath string `json:"disk_path"`
}

func (n PublicStorageNode) MarshalJSON() ([]byte, error) {
	path := any(n.DiskPath)
	if n.DiskPath == "" {
		path = nil
	}
	return json.Marshal(struct {
		Name     string `json:"name"`
		DiskPath any    `json:"disk_path"`
	}{Name: n.Name, DiskPath: path})
}

type PublicStorageLocation struct {
	Status     string              `json:"status"`
	Kind       string              `json:"kind"`
	Nodes      []PublicStorageNode `json:"nodes"`
	ObservedAt *string             `json:"observed_at"`
}

type PublicHomeBackend struct {
	Kind         string     `json:"kind,omitempty"`
	Namespace    string     `json:"namespace,omitempty"`
	Claim        string     `json:"claim,omitempty"`
	StorageClass string     `json:"storage_class,omitempty"`
	CSIDriver    string     `json:"csi_driver,omitempty"`
	VolumeName   string     `json:"volume_name,omitempty"`
	UID          *int       `json:"uid,omitempty"`
	GID          *int       `json:"gid,omitempty"`
	ProjectID    *int       `json:"project_id,omitempty"`
	RegisteredAt *time.Time `json:"registered_at,omitempty"`
}

type PublicHomeError struct {
	Code      string     `json:"code"`
	Message   string     `json:"message"`
	At        *time.Time `json:"at,omitempty"`
	Retryable bool       `json:"retryable"`
}

type PublicDiskUsage struct {
	Status         string  `json:"status"`
	TotalBytes     *int64  `json:"total_bytes"`
	UsedBytes      *int64  `json:"used_bytes"`
	AvailableBytes *int64  `json:"available_bytes"`
	Files          *int64  `json:"files,omitempty"`
	FreeFiles      *int64  `json:"free_files,omitempty"`
	ObservedAt     *string `json:"observed_at"`
	Source         string  `json:"source"`
}

type PublicHome struct {
	CoderUserID     uuid.UUID              `json:"coder_user_id"`
	Status          model.HomeStatus       `json:"status"`
	Quota           PublicHomeQuota        `json:"quota"`
	Backend         *PublicHomeBackend     `json:"backend,omitempty"`
	DiskUsage       *PublicDiskUsage       `json:"disk_usage,omitempty"`
	StorageLocation *PublicStorageLocation `json:"storage_location,omitempty"`
	LastError       *PublicHomeError       `json:"last_error,omitempty"`
	ProvisionTaskID *uuid.UUID             `json:"provision_task_id,omitempty"`
	UpdatedAt       *time.Time             `json:"updated_at,omitempty"`
}

type PublicPool struct {
	ID                  model.PoolID `json:"id"`
	DisplayName         string       `json:"display_name"`
	Open                bool         `json:"open"`
	ClosedReason        string       `json:"closed_reason,omitempty"`
	RequiresApprovalFor []model.Tier `json:"requires_approval_for"`
	GPUModel            string       `json:"gpu_model"`
	GPUCountTotal       *int         `json:"gpu_count_total"`
	GPUCountAllocated   *int         `json:"gpu_count_allocated"`
	MaxLeaseSeconds     int64        `json:"max_lease_seconds"`
}

type PublicRequestDecision struct {
	ActorID   uuid.UUID `json:"actor_id"`
	Reason    string    `json:"reason"`
	DecidedAt time.Time `json:"decided_at"`
}

type PublicRequest struct {
	ID              uuid.UUID              `json:"id"`
	SubjectID       uuid.UUID              `json:"subject_id"`
	Subject         *PublicSubject         `json:"subject,omitempty"`
	Status          model.RequestStatus    `json:"status"`
	Spec            model.Spec             `json:"spec"`
	DurationSeconds int64                  `json:"duration_seconds"`
	Reason          string                 `json:"reason,omitempty"`
	WorkspaceID     *uuid.UUID             `json:"workspace_id"`
	Pool            model.PoolID           `json:"pool"`
	GPUTier         string                 `json:"gpu_tier,omitempty"`
	GPUScope        string                 `json:"gpu_scope,omitempty"`
	Decision        *PublicRequestDecision `json:"decision,omitempty"`
	GrantID         *uuid.UUID             `json:"grant_id"`
	CreatedAt       time.Time              `json:"created_at"`
	UpdatedAt       time.Time              `json:"updated_at"`
}

type PublicMe struct {
	TrainingAllowance *model.TrainingAllowance `json:"training_allowance,omitempty"`
	Subject           PublicSubject            `json:"subject"`
	Usage             PublicUsageView          `json:"usage"`
	Grants            []PublicGrant            `json:"grants"`
	Home              PublicHome               `json:"home"`
	Pools             []PublicPool             `json:"pools"`
	CSRFToken         string                   `json:"csrf_token"`
}

func subjectView(s model.Subject) PublicSubject {
	return PublicSubject{CoderUserID: s.CoderUserID, Username: s.Username, DisplayName: s.DisplayName,
		Tier: s.Tier, IsAdmin: s.IsAdmin, Status: s.Status}
}

func budgetView(b model.Budget) PublicBudget {
	return PublicBudget{CPUMillicores: b.CPUMillicores, MemoryBytes: b.MemoryBytes,
		GPUStandard: b.GPUStandard, GPUPremium: b.GPUPremium, MaxWorkspaces: b.MaxWorkspaces,
		ScratchBytes: b.ScratchBytes, HomeBytes: b.HomeBytes}
}

func usageView(c model.Counters) PublicUsage {
	return PublicUsage{CPUMillicores: i64ptr(c.CPUMillicores), MemoryBytes: i64ptr(c.MemoryBytes),
		GPUStandard: i64ptr(c.GPUStandard), GPUPremium: i64ptr(c.GPUPremium),
		Workspaces: i64ptr(c.Workspaces), ScratchBytes: i64ptr(c.ScratchBytes)}
}

func effectiveView(a *engine.Account) PublicUsage {
	e := a.Effective()
	return usageView(e)
}

func accountUsage(a *engine.Account) PublicUsageView {
	_, over := a.OverBudget()
	return PublicUsageView{Limits: budgetView(a.Limits), Usage: usageView(a.Usage),
		Reserved: usageView(a.Reserved), Effective: effectiveView(a), UsageSource: "ledger", OverBudget: over}
}

func grantViews(grants []model.Grant, now time.Time) []PublicGrant {
	items := make([]PublicGrant, 0, len(grants))
	for _, grant := range grants {
		items = append(items, grantView(grant, now))
	}
	return items
}

func grantView(g model.Grant, now time.Time) PublicGrant {
	return PublicGrant{
		ActiveTrainingID: g.ActiveTrainingID,
		ID:               g.ID, SubjectID: g.SubjectID, RequestID: g.RequestID,
		Spec: PublicGrantSpec{Pool: g.Pool, GPUTier: g.GPUTier, GPUScope: g.GPUScope, MaxSpec: g.MaxSpec, MaxUses: g.MaxUses,
			MaxConcurrent: g.MaxConcurrent},
		State: g.StateAt(now), RunSeconds: g.RunSeconds, DispatchedAt: g.DispatchedAt, RunDeadline: g.RunDeadline,
		ValidFrom: g.ValidFrom, ValidUntil: g.ValidUntil,
		UsesConsumed: g.UsesConsumed, WorkspaceID: g.WorkspaceID, RevokedAt: g.RevokedAt,
		RevokeReason: g.RevokeReason, CreatedBy: &g.CreatedBy, CreatedAt: g.CreatedAt,
	}
}

func homeView(h model.Home) PublicHome {
	out := PublicHome{CoderUserID: h.CoderUserID, Status: h.Status,
		Quota: PublicHomeQuota{Configured: h.Configured(), HardLimitBytes: h.HardLimitBytes,
			UsedBytes: h.UsedBytes, RequestedBytes: h.RequestedBytes, Enforce: enforceOrDefault(h.Enforce)},
		ProvisionTaskID: h.ProvisionTaskID}
	if h.UpdatedAt.IsZero() == false {
		t := h.UpdatedAt
		out.UpdatedAt = &t
	}
	if h.BackendKind != "" || h.VolumeName != "" {
		out.Backend = &PublicHomeBackend{Kind: h.BackendKind, Namespace: h.Namespace, Claim: h.Claim,
			StorageClass: h.StorageClass, CSIDriver: h.CSIDriver, VolumeName: h.VolumeName,
			UID: h.UID, GID: h.GID, ProjectID: h.ProjectID, RegisteredAt: h.RegisteredAt}
	}
	if h.LastErrorCode != "" || h.LastErrorMsg != "" {
		out.LastError = &PublicHomeError{Code: h.LastErrorCode, Message: h.LastErrorMsg,
			At: h.LastErrorAt, Retryable: h.LastErrorRetry}
	}
	return out
}

func enforceOrDefault(v string) string {
	switch v {
	case "project-quota", "project_quota":
		return "project_quota"
	case "filesystem-quota", "filesystem_quota":
		return "filesystem_quota"
	case "longhorn":
		return "longhorn"
	default:
		return "unknown"
	}
}

func poolView(p model.Pool) PublicPool {
	approvals := p.RequiresApprovalFor
	if approvals == nil {
		approvals = []model.Tier{}
	}
	return PublicPool{ID: p.ID, DisplayName: p.DisplayName, Open: p.Open,
		ClosedReason: p.ClosedReason, RequiresApprovalFor: approvals, GPUModel: p.GPUModel,
		GPUCountTotal: p.GPUCountTotal, GPUCountAllocated: p.GPUCountAllocated,
		MaxLeaseSeconds: p.MaxLeaseSeconds}
}

func requestView(r model.AccessRequest) PublicRequest {
	out := PublicRequest{ID: r.ID, SubjectID: r.SubjectID, Status: r.Status, Spec: r.Spec,
		DurationSeconds: r.DurationSeconds, Reason: r.Reason, WorkspaceID: r.WorkspaceID,
		Pool: r.Pool, GPUTier: r.GPUTier, GPUScope: r.GPUScope, GrantID: r.GrantID, CreatedAt: r.CreatedAt, UpdatedAt: r.UpdatedAt}
	if r.DecisionActorID != nil && r.DecidedAt != nil {
		out.Decision = &PublicRequestDecision{ActorID: *r.DecisionActorID,
			Reason: r.DecisionReason, DecidedAt: *r.DecidedAt}
	}
	return out
}

func i64ptr(v int64) *int64 { return &v }
