package model

import (
	"strings"
	"time"

	"github.com/google/uuid"
)

// Grant is a time-boxed permission to request a bounded spec in one pool. It is
// bound to a subject, and optionally to a single workspace. It is never a
// bearer token: every use is checked server side against this record.
type Grant struct {
	RunDeadline   *time.Time `json:"run_deadline,omitempty"`
	RunSeconds    int        `json:"run_seconds,omitempty"`
	DispatchedAt  *time.Time `json:"dispatched_at,omitempty"`
	ID            uuid.UUID  `json:"id"`
	GPUTier       string     `json:"gpu_tier,omitempty"`
	GPUScope      string     `json:"gpu_scope,omitempty"`
	SubjectID     uuid.UUID  `json:"subject_id"`
	RequestID     uuid.UUID  `json:"request_id"`
	Pool          PoolID     `json:"pool"`
	MaxSpec       Spec       `json:"max_spec"`
	MaxUses       int        `json:"max_uses"`
	MaxConcurrent int        `json:"max_concurrent"`
	UsesConsumed  int        `json:"uses_consumed"`
	WorkspaceID   *uuid.UUID `json:"workspace_id,omitempty"`
	ValidFrom     time.Time  `json:"valid_from"`
	ValidUntil    time.Time  `json:"valid_until"`
	RevokedAt     *time.Time `json:"revoked_at,omitempty"`
	RevokeReason  string     `json:"revoke_reason,omitempty"`
	CreatedBy     uuid.UUID  `json:"created_by"`
	CreatedAt     time.Time  `json:"created_at"`
}

// StateAt derives the lifecycle state from the clock. It is a pure function so
// that a missed cron job can never leave an expired grant usable.
func (g Grant) StateAt(now time.Time) GrantState {
	switch {
	case g.RevokedAt != nil:
		return GrantRevoked
	case g.GPUScope == TrainingGrant && g.RunDeadline != nil:
		return GrantInUse
	case now.Before(g.ValidFrom):
		return GrantScheduled
	case !now.Before(g.ValidUntil):
		return GrantExpired
	case g.UsesConsumed >= g.MaxUses:
		return GrantExhausted
	default:
		return GrantActive
	}
}

// Covers reports whether this grant authorises spec for subject in pool. The
// validity window is half open: [ValidFrom, ValidUntil).
func (g Grant) Covers(subject uuid.UUID, pool PoolID, spec Spec, workspaceID *uuid.UUID, now time.Time) (bool, string) {
	// Single-use training approvals are evaluated only by the job dispatcher.
	if g.GPUScope == TrainingGrant {
		return false, "training_only"
	}
	if g.SubjectID != subject {
		return false, "grant_subject_mismatch"
	}
	if g.Pool != pool {
		return false, "grant_pool_mismatch"
	}
	switch g.StateAt(now) {
	case GrantScheduled:
		return false, "grant_not_yet_valid"
	case GrantExpired:
		return false, "grant_expired"
	case GrantRevoked:
		return false, "grant_revoked"
	case GrantExhausted:
		return false, "grant_exhausted"
	}
	if g.GPUScope == "tier_extra" {
		if spec.GPUTypeID == "" {
			return false, "gpu_type_required"
		}
		// Extra cards are consumed only above the account's base allowance;
		// the effective allowance is checked by admission after adding headroom.
	} else if g.GPUScope == "tier" {
		if spec.GPUTypeID == "" {
			return false, "gpu_type_required"
		}
		if spec.GPUStandard+spec.GPUPremium > g.MaxSpec.GPUStandard+g.MaxSpec.GPUPremium {
			return false, "grant_spec_exceeded"
		}
	} else {
		if spec.GPUTypeID != g.MaxSpec.GPUTypeID {
			return false, "grant_gpu_type_mismatch"
		}
		if !spec.Fits(g.MaxSpec) {
			return false, "grant_spec_exceeded"
		}
	}
	if g.WorkspaceID != nil {
		if workspaceID == nil || *g.WorkspaceID != *workspaceID {
			return false, "grant_workspace_mismatch"
		}
	}
	return true, ""
}

// AccessRequest is a user's application for elevated access.
type AccessRequest struct {
	ID              uuid.UUID     `json:"id"`
	GPUTier         string        `json:"gpu_tier,omitempty"`
	GPUScope        string        `json:"gpu_scope,omitempty"`
	SubjectID       uuid.UUID     `json:"subject_id"`
	Status          RequestStatus `json:"status"`
	Pool            PoolID        `json:"pool"`
	Spec            Spec          `json:"spec"`
	DurationSeconds int64         `json:"duration_seconds"`
	Reason          string        `json:"reason"`
	WorkspaceID     *uuid.UUID    `json:"workspace_id,omitempty"`
	DecisionActorID *uuid.UUID    `json:"decision_actor_id,omitempty"`
	DecisionReason  string        `json:"decision_reason,omitempty"`
	DecidedAt       *time.Time    `json:"decided_at,omitempty"`
	GrantID         *uuid.UUID    `json:"grant_id,omitempty"`
	CreatedAt       time.Time     `json:"created_at"`
	UpdatedAt       time.Time     `json:"updated_at"`
}

// Reservation is the ledger's record of capacity set aside for one build.
type Reservation struct {
	ID            uuid.UUID        `json:"id"`
	SubjectID     uuid.UUID        `json:"subject_id"`
	WorkspaceID   uuid.UUID        `json:"workspace_id"`
	GrantID       *uuid.UUID       `json:"grant_id,omitempty"`
	Pool          PoolID           `json:"pool"`
	Spec          Spec             `json:"spec"`
	State         ReservationState `json:"state"`
	AddsWorkspace bool             `json:"adds_workspace"`
	BuildIntentID uuid.UUID        `json:"build_intent_id"`
	BuildID       *uuid.UUID       `json:"build_id,omitempty"`
	SpecRevision  int64            `json:"spec_revision"`
	ExtraGPUCards int              `json:"extra_gpu_cards,omitempty"`
	CreatedAt     time.Time        `json:"created_at"`
	ExpiresAt     time.Time        `json:"expires_at"`
	CommittedAt   *time.Time       `json:"committed_at,omitempty"`
	ReleasedAt    *time.Time       `json:"released_at,omitempty"`
	ReleaseReason ReleaseReason    `json:"release_reason,omitempty"`
}

// Home is the personal storage record. Status and quota are separate: a ready
// volume with no enforced limit is not usable.
type Home struct {
	CoderUserID         uuid.UUID  `json:"coder_user_id"`
	Status              HomeStatus `json:"status"`
	HardLimitBytes      *int64     `json:"hard_limit_bytes,omitempty"`
	UsedBytes           *int64     `json:"used_bytes,omitempty"`
	Enforce             string     `json:"enforce,omitempty"`
	BackendKind         string     `json:"backend_kind,omitempty"`
	Namespace           string     `json:"namespace,omitempty"`
	Claim               string     `json:"claim,omitempty"`
	StorageClass        string     `json:"storage_class,omitempty"`
	CSIDriver           string     `json:"csi_driver,omitempty"`
	RequestedBytes      *int64     `json:"requested_bytes,omitempty"`
	BackupGeneration    string     `json:"backup_generation,omitempty"`
	BackupConsistency   string     `json:"backup_consistency,omitempty"`
	LastBackupSuccessAt *time.Time `json:"last_backup_success_at,omitempty"`
	VolumeName          string     `json:"volume_name,omitempty"`
	UID                 *int       `json:"uid,omitempty"`
	GID                 *int       `json:"gid,omitempty"`
	ProjectID           *int       `json:"project_id,omitempty"`
	RegisteredAt        *time.Time `json:"registered_at,omitempty"`
	LastErrorCode       string     `json:"last_error_code,omitempty"`
	LastErrorMsg        string     `json:"last_error_message,omitempty"`
	LastErrorAt         *time.Time `json:"last_error_at,omitempty"`
	LastErrorRetry      bool       `json:"last_error_retryable,omitempty"`
	ProvisionTaskID     *uuid.UUID `json:"provision_task_id,omitempty"`
	UpdatedAt           time.Time  `json:"updated_at"`
}

// Configured reports whether the home has an enforced capacity. Both ready and
// configured are required before a workspace may start.
func (h Home) Configured() bool { return h.HardLimitBytes != nil && *h.HardLimitBytes > 0 }

// Pool is the operator-facing classification of hardware.
type Pool struct {
	ID                  PoolID      `json:"id"`
	DisplayName         string      `json:"display_name"`
	Open                bool        `json:"open"`
	ClosedReason        string      `json:"closed_reason,omitempty"`
	TemplateIDs         []uuid.UUID `json:"-"`
	RequiresApprovalFor []Tier      `json:"requires_approval_for"`
	GPUModel            string      `json:"gpu_model"`
	GPUCountTotal       *int        `json:"gpu_count_total"`
	GPUCountAllocated   *int        `json:"gpu_count_allocated"`
	MaxLeaseSeconds     int64       `json:"max_lease_seconds"`
}

// WorkspaceBinding is the immutable link between a Coder workspace and the
// policy records. It is the only trusted source for W3 admission.
type WorkspaceBinding struct {
	WorkspaceID           uuid.UUID         `json:"workspace_id"`
	WorkspaceName         string            `json:"workspace_name,omitempty"`
	CoderUserID           uuid.UUID         `json:"coder_user_id"`
	TemplateID            uuid.UUID         `json:"template_id"`
	TemplateVersionID     uuid.UUID         `json:"template_version_id"`
	Namespace             string            `json:"namespace"`
	Pool                  PoolID            `json:"pool,omitempty"`
	Spec                  Spec              `json:"spec"`
	ReservationID         uuid.UUID         `json:"reservation_id"`
	BuildID               *uuid.UUID        `json:"build_id,omitempty"`
	RegisteredAt          time.Time         `json:"registered_at"`
	SpecRevision          int64             `json:"spec_revision"`
	OwnerLabel            string            `json:"owner_label,omitempty"`
	HomeClaim             string            `json:"home_claim,omitempty"`
	GPUNodeSelector       map[string]string `json:"gpu_node_selector,omitempty"`
	GPUVisibleMemoryBytes int64             `json:"gpu_visible_memory_bytes,omitempty"`
	GPUNominalMemoryBytes int64             `json:"gpu_nominal_memory_bytes,omitempty"`
	GPUWholeCard          bool              `json:"gpu_whole_card,omitempty"`
	GPUMixedCardNode      bool              `json:"gpu_mixed_card_node,omitempty"`
}

// AuditEvent is append only. ActorID is the nil UUID for system actions.
type AuditEvent struct {
	ID            uuid.UUID      `json:"id"`
	Action        string         `json:"action"`
	ActorID       uuid.UUID      `json:"actor_id"`
	SubjectID     *uuid.UUID     `json:"subject_id,omitempty"`
	ResourceType  string         `json:"resource_type,omitempty"`
	ResourceID    string         `json:"resource_id,omitempty"`
	Decision      string         `json:"decision,omitempty"`
	Reason        string         `json:"reason,omitempty"`
	OldState      map[string]any `json:"old_state,omitempty"`
	NewState      map[string]any `json:"new_state,omitempty"`
	CorrelationID string         `json:"correlation_id,omitempty"`
	SourceIP      string         `json:"source_ip,omitempty"`
	WorkspaceID   *uuid.UUID     `json:"workspace_id,omitempty"`
	GrantID       *uuid.UUID     `json:"grant_id,omitempty"`
	OccurredAt    time.Time      `json:"occurred_at"`
}

// Subject is the user-facing identity projection.
type Subject struct {
	CoderUserID uuid.UUID     `json:"coder_user_id"`
	Username    string        `json:"username"`
	DisplayName string        `json:"display_name,omitempty"`
	Tier        Tier          `json:"tier"`
	IsAdmin     bool          `json:"is_admin"`
	Status      AccountStatus `json:"status"`
}

// NamespaceFor derives the per-user Kubernetes namespace. ADR-002 fixes it as
// "coder-u-" plus the full canonical UUID; it is never truncated.
func NamespaceFor(id uuid.UUID) string { return "coder-u-" + id.String() }

// OwnerLabel is the value of lab.example/owner-id for a user.
func OwnerLabel(id uuid.UUID) string { return id.String() }

// HomeClaim is the personal PVC name: home-<uuid32>.
func HomeClaim(id uuid.UUID) string { return "home-" + strings.ReplaceAll(id.String(), "-", "") }

// PolicySnapshot is the read-only admission view served to W3. It has no side
// effects; a positive snapshot is not a reservation.
type PolicySnapshot struct {
	Subject         Subject   `json:"subject"`
	Limits          Budget    `json:"limits"`
	Usage           Counters  `json:"usage"`
	Reserved        Counters  `json:"reserved"`
	EffectiveGrants []Grant   `json:"effective_grants"`
	HomeReady       bool      `json:"home_ready"`
	PoolsAllowed    []PoolID  `json:"pools_allowed"`
	Revision        int64     `json:"revision"`
	ObservedAt      time.Time `json:"observed_at"`
}

// NamespaceDesired is the projected Kubernetes quota for one user.
type NamespaceDesired struct {
	CoderUserID uuid.UUID         `json:"coder_user_id"`
	Namespace   string            `json:"namespace"`
	Revision    int64             `json:"revision"`
	Quota       Budget            `json:"quota"`
	Labels      map[string]string `json:"labels"`
}

// SpecRevision is the version of a workspace spec. A new build may raise it.
type NamespaceStatusRow struct {
	CoderUserID uuid.UUID `json:"user_id"`
	Namespace   string    `json:"namespace"`
	Tier        Tier      `json:"tier,omitempty"`
	Suspended   bool      `json:"suspended"`
	Ready       bool      `json:"ready"`
	Applied     int       `json:"applied"`
	Revision    int64     `json:"revision"`
	Message     string    `json:"message,omitempty"`
}

// Accessors that treat an unconfigured budget as zero, never as unlimited.
func (b Budget) CPUMillicoresValue() int64 { return limitOrZero(b.CPUMillicores) }
func (b Budget) MemoryBytesValue() int64   { return limitOrZero(b.MemoryBytes) }
func (b Budget) GPUValue() int64 {
	return int64PtrOrZero(b.GPUStandard) + int64PtrOrZero(b.GPUPremium)
}

func limitOrZero(v *int64) int64 {
	if v == nil {
		return 0
	}
	return *v
}

func int64PtrOrZero(v *int) int64 {
	if v == nil {
		return 0
	}
	return int64(*v)
}

// ScratchBytesValue treats an unconfigured scratch budget as zero.
func (b Budget) ScratchBytesValue() int64 { return limitOrZero(b.ScratchBytes) }

// Additional release reasons from the runtime evidence schema.
const (
	ReleaseStopped ReleaseReason = "stopped"
	ReleaseDeleted ReleaseReason = "deleted"
)
