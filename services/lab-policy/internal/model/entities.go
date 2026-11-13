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
	ID            uuid.UUID  `json:"id"`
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
	if !spec.Fits(g.MaxSpec) {
		return false, "grant_spec_exceeded"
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
	CreatedAt     time.Time        `json:"created_at"`
	ExpiresAt     time.Time        `json:"expires_at"`
	CommittedAt   *time.Time       `json:"committed_at,omitempty"`
	ReleasedAt    *time.Time       `json:"released_at,omitempty"`
	ReleaseReason ReleaseReason    `json:"release_reason,omitempty"`
}

// Home is the personal storage record. Status and quota are separate: a ready
// volume with no enforced limit is not usable.
type Home struct {
	CoderUserID     uuid.UUID  `json:"coder_user_id"`
	Status          HomeStatus `json:"status"`
	HardLimitBytes  *int64     `json:"hard_limit_bytes,omitempty"`
	UsedBytes       *int64     `json:"used_bytes,omitempty"`
	Enforce         string     `json:"enforce,omitempty"`
	BackendKind     string     `json:"backend_kind,omitempty"`
	VolumeName      string     `json:"volume_name,omitempty"`
	UID             *int       `json:"uid,omitempty"`
	GID             *int       `json:"gid,omitempty"`
	ProjectID       *int       `json:"project_id,omitempty"`
	RegisteredAt    *time.Time `json:"registered_at,omitempty"`
	LastErrorCode   string     `json:"last_error_code,omitempty"`
	LastErrorMsg    string     `json:"last_error_message,omitempty"`
	LastErrorAt     *time.Time `json:"last_error_at,omitempty"`
	LastErrorRetry  bool       `json:"last_error_retryable,omitempty"`
	ProvisionTaskID *uuid.UUID `json:"provision_task_id,omitempty"`
	UpdatedAt       time.Time  `json:"updated_at"`
}

// Configured reports whether the home has an enforced capacity. Both ready and
// configured are required before a workspace may start.
func (h Home) Configured() bool { return h.HardLimitBytes != nil && *h.HardLimitBytes > 0 }

// Pool is the operator-facing classification of hardware.
type Pool struct {
	ID                 PoolID   `json:"id"`
	DisplayName        string   `json:"display_name"`
	Open               bool     `json:"open"`
	ClosedReason       string   `json:"closed_reason,omitempty"`
	TemplateIDs        []uuid.UUID `json:"-"`
	RequiresApprovalFor []Tier  `json:"requires_approval_for"`
	GPUModel           string   `json:"gpu_model"`
	GPUCountTotal      *int     `json:"gpu_count_total"`
	GPUCountAllocated  *int     `json:"gpu_count_allocated"`
	MaxLeaseSeconds    int64    `json:"max_lease_seconds"`
}

// WorkspaceBinding is the immutable link between a Coder workspace and the
// policy records. It is the only trusted source for W3 admission.
type WorkspaceBinding struct {
	WorkspaceID       uuid.UUID `json:"workspace_id"`
	WorkspaceName     string    `json:"workspace_name,omitempty"`
	CoderUserID       uuid.UUID `json:"coder_user_id"`
	TemplateID        uuid.UUID `json:"template_id"`
	TemplateVersionID uuid.UUID `json:"template_version_id"`
	Namespace         string    `json:"namespace"`
	Pool              PoolID    `json:"pool,omitempty"`
	Spec              Spec      `json:"spec"`
	ReservationID     uuid.UUID `json:"reservation_id"`
	BuildID           *uuid.UUID `json:"build_id,omitempty"`
	RegisteredAt      time.Time `json:"registered_at"`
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

// NamespaceFor derives the per-user Kubernetes namespace. It is a pure function
// so Terraform and the policy service cannot drift: the template computes
// "lab-ws-" + first 8 hex chars of the user UUID with dashes removed.
func NamespaceFor(id uuid.UUID) string {
	s := strings.ReplaceAll(id.String(), "-", "")
	return "lab-ws-" + s[:8]
}

// PolicySnapshot is the read-only admission view served to W3. It has no side
// effects; a positive snapshot is not a reservation.
type PolicySnapshot struct {
	Subject         Subject    `json:"subject"`
	Limits          Budget     `json:"limits"`
	Usage           Counters   `json:"usage"`
	Reserved        Counters   `json:"reserved"`
	EffectiveGrants []Grant    `json:"effective_grants"`
	HomeReady       bool       `json:"home_ready"`
	PoolsAllowed    []PoolID   `json:"pools_allowed"`
	Revision        int64      `json:"revision"`
	ObservedAt      time.Time  `json:"observed_at"`
}

// NamespaceDesired is the projected Kubernetes quota for one user.
type NamespaceDesired struct {
	CoderUserID uuid.UUID         `json:"coder_user_id"`
	Namespace   string            `json:"namespace"`
	Revision    int64             `json:"revision"`
	Quota       Budget            `json:"quota"`
	Labels      map[string]string `json:"labels"`
}
