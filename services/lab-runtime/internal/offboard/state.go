package offboard

import (
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

const (
	StateStopped  = "stopped"
	StateStopping = "stopping"
	StateBlocked  = "blocked"
	StateFailed   = "failed"
)

// AccountState is the optional whole-account suspension result. Exchange-only
// revocation records observed status and never calls SuspendUser.
type AccountState struct {
	State       string    `json:"state,omitempty"`
	Attempt     int       `json:"attempt,omitempty"`
	NextAttempt time.Time `json:"next_attempt,omitempty"`
	LastError   string    `json:"last_error,omitempty"`
	UpdatedAt   time.Time `json:"updated_at,omitempty"`
}

// WorkspaceState is persisted across process restarts for one Coder workspace
// and build. It is intentionally not keyed by namespace only.
type WorkspaceState struct {
	WorkspaceID string    `json:"workspace_id"`
	BuildID     string    `json:"build_id"`
	State       string    `json:"state,omitempty"`
	StopBuildID string    `json:"stop_build_id,omitempty"`
	PodUIDs     []string  `json:"pod_uids,omitempty"`
	Attempt     int       `json:"attempt,omitempty"`
	NextAttempt time.Time `json:"next_attempt,omitempty"`
	LastError   string    `json:"last_error,omitempty"`
	UpdatedAt   time.Time `json:"updated_at,omitempty"`
}

type State struct {
	Version            int                       `json:"version"`
	OwnerID            string                    `json:"owner_id,omitempty"`
	StorageID          string                    `json:"storage_id,omitempty"`
	Claim              string                    `json:"claim,omitempty"`
	Generation         int64                     `json:"generation,omitempty"`
	Phase              string                    `json:"phase,omitempty"`
	LeaseUntil         time.Time                 `json:"lease_until,omitempty"`
	LeaseHolder        string                    `json:"lease_holder,omitempty"`
	Account            AccountState              `json:"account,omitempty"`
	Workspaces         map[string]WorkspaceState `json:"workspaces,omitempty"`
	DAVLeftovers       []string                  `json:"dav_leftovers,omitempty"`
	BootstrapLeftovers []string                  `json:"bootstrap_leftovers,omitempty"`
	UnknownLeftovers   []string                  `json:"unknown_leftovers,omitempty"`
	LastError          string                    `json:"last_error,omitempty"`
	UpdatedAt          time.Time                 `json:"updated_at,omitempty"`
}

func (e *Executor) now() time.Time {
	if e.Now != nil {
		return e.Now()
	}
	return time.Now()
}

func (e *Executor) baseBackoff() time.Duration {
	if e.BaseBackoff <= 0 {
		return 5 * time.Second
	}
	return e.BaseBackoff
}

func (e *Executor) maxBackoff() time.Duration {
	if e.MaxBackoff <= 0 {
		return 5 * time.Minute
	}
	return e.MaxBackoff
}

func (e *Executor) backoff(attempt int, now time.Time) time.Time {
	if attempt < 1 {
		attempt = 1
	}
	if attempt > 12 {
		attempt = 12
	}
	base := e.baseBackoff()
	delay := base
	for i := 1; i < attempt; i++ {
		delay *= 2
		if delay >= e.maxBackoff() {
			delay = e.maxBackoff()
			break
		}
	}
	if delay > e.maxBackoff() {
		delay = e.maxBackoff()
	}
	return now.Add(delay)
}

func (e *Executor) freshState(user policy.User, now time.Time) State {
	state := State{Version: 1, OwnerID: e.OwnerID, StorageID: e.StorageID,
		Workspaces: map[string]WorkspaceState{}, UpdatedAt: now}
	if user.Exchange != nil {
		state.Claim = user.Exchange.Claim
		state.Generation = user.Exchange.Generation
		state.Phase = user.Exchange.Phase
	}
	e.applyLease(&state, now)
	return state
}

func workspaceKey(workspaceID, buildID string) string { return workspaceID + "/" + buildID }

func (s State) sameEvent(e *Executor, ex *policy.ExchangeProjection) bool {
	if s.OwnerID != e.OwnerID || s.StorageID != e.StorageID {
		return false
	}
	if ex == nil {
		return s.Phase == "" && s.Generation == 0 && s.Claim == ""
	}
	return ex.StorageID == s.StorageID && ex.Phase == s.Phase && ex.Generation == s.Generation && ex.Claim == s.Claim
}
