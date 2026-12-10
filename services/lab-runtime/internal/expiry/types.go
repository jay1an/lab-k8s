// Package expiry stops workspaces that still depend on an expired temporary
// GPU lease. It is deliberately independent of the controller so it can run
// with an explicit Coder write token and an opt-in flag.
package expiry

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"sync"
	"time"
)

// Candidate is W2's discovery row for one active temporary GPU lease. It is
// never sufficient proof: the protected Verify call must confirm the latest
// ledger before a stop or a base conversion.
type Candidate struct {
	OwnerID       string    `json:"owner_id"`
	WorkspaceID   string    `json:"workspace_id"`
	Namespace     string    `json:"namespace"`
	BuildID       string    `json:"build_id"`
	ReservationID string    `json:"reservation_id"`
	GrantID       string    `json:"grant_id"`
	SpecRevision  int64     `json:"spec_revision"`
	ExpiresAt     time.Time `json:"expires_at"`
	GPUCards      int       `json:"gpu_cards,omitempty"`
	BorrowedCards int       `json:"borrowed_cards,omitempty"`
}

// UnmarshalJSON preserves the W2 candidate contract: gpu_cards is the actual
// number of borrowed cards. borrowed_cards is accepted as an explicit alias in
// newer fixtures, but must never leave BorrowedCards at zero when gpu_cards is
// present.
func (c *Candidate) UnmarshalJSON(data []byte) error {
	type alias Candidate
	var a alias
	if err := json.Unmarshal(data, &a); err != nil {
		return err
	}
	*c = Candidate(a)
	if c.BorrowedCards == 0 {
		c.BorrowedCards = c.GPUCards
	}
	return nil
}

func (c Candidate) Validate() error {
	for name, value := range map[string]string{
		"owner_id": c.OwnerID, "workspace_id": c.WorkspaceID, "namespace": c.Namespace,
		"build_id": c.BuildID, "reservation_id": c.ReservationID, "grant_id": c.GrantID,
	} {
		if value == "" {
			return fmt.Errorf("candidate is missing %s", name)
		}
	}
	if c.SpecRevision < 1 {
		return fmt.Errorf("candidate has invalid spec_revision")
	}
	if c.ExpiresAt.IsZero() {
		return fmt.Errorf("candidate has no expires_at")
	}
	return nil
}

func (c Candidate) Identity() string {
	return fmt.Sprintf("%s/%s/%s", c.WorkspaceID, c.BuildID, c.ReservationID)
}

// Snapshot is W2's discovery response: {before, items}.
type Snapshot struct {
	Before     time.Time   `json:"before"`
	Version    int64       `json:"version,omitempty"`
	Candidates []Candidate `json:"items"`
}

// Verification is W2's latest-ledger decision. It must be called before every
// stop; "converted" is only accepted after Policy confirmed the conversion.
type Verification struct {
	OwnerID        string    `json:"owner_id"`
	WorkspaceID    string    `json:"workspace_id"`
	BuildID        string    `json:"build_id"`
	ReservationID  string    `json:"reservation_id"`
	GrantID        string    `json:"grant_id"`
	Pool           string    `json:"pool"`
	DependsOnExtra bool      `json:"depends_on_extra"`
	GPUCards       int       `json:"gpu_cards"`
	BaseLimitCards int       `json:"base_limit_cards"`
	BaseUsedOther  int       `json:"base_used_other_cards"`
	ExtraCards     int       `json:"extra_cards"`
	SpecRevision   int64     `json:"spec_revision"`
	Namespace      string    `json:"namespace"`
	ExpiresAt      time.Time `json:"expires_at"`
	Action         string    `json:"action"`
	Reason         string    `json:"reason"`
	Version        int64     `json:"version,omitempty"`
}

// Validate proves this verdict belongs to the exact candidate and that a stop
// is backed by a live extra dependency. A bare {"action":"stop"} is invalid.
func (v Verification) Validate(c Candidate) error {
	if v.Action != "stop" && v.Action != "converted" && v.Action != "renewed" && v.Action != "stale" && v.Action != "no_op" {
		return fmt.Errorf("verification has unknown action %q", v.Action)
	}
	if v.OwnerID != c.OwnerID || v.WorkspaceID != c.WorkspaceID || v.BuildID != c.BuildID ||
		v.ReservationID != c.ReservationID || v.GrantID != c.GrantID || v.Namespace != c.Namespace {
		return errors.New("verification identity does not match the candidate")
	}
	if v.SpecRevision != c.SpecRevision {
		return errors.New("verification spec_revision does not match the candidate")
	}
	if !v.ExpiresAt.Equal(c.ExpiresAt) {
		return errors.New("verification expiry does not match the candidate")
	}
	if v.Action == "stop" {
		if !v.DependsOnExtra {
			return errors.New("stop decision does not confirm borrowed extra GPU capacity")
		}
		if v.ExtraCards <= 0 || c.BorrowedCards <= 0 || v.ExtraCards != c.BorrowedCards {
			return errors.New("stop decision borrowed card count is missing or does not match the candidate")
		}
	}
	return nil
}

// Scope limits expiry reads/stops to the named pilot resources. An empty
// dimension is unconstrained; all dimensions empty (or AllowAll) is explicit.
type Scope struct {
	OwnerIDs     map[string]struct{}
	WorkspaceIDs map[string]struct{}
	BuildIDs     map[string]struct{}
	AllowAll     bool
}

func NewScope(owners, workspaces, builds []string) Scope {
	toSet := func(values []string) map[string]struct{} {
		out := map[string]struct{}{}
		for _, value := range values {
			if value != "" {
				out[value] = struct{}{}
			}
		}
		return out
	}
	return Scope{OwnerIDs: toSet(owners), WorkspaceIDs: toSet(workspaces), BuildIDs: toSet(builds)}
}

func (s Scope) Allows(c Candidate) bool {
	if s.AllowAll {
		return true
	}
	if len(s.OwnerIDs) == 0 && len(s.WorkspaceIDs) == 0 && len(s.BuildIDs) == 0 {
		return false
	}
	if len(s.OwnerIDs) > 0 {
		if _, ok := s.OwnerIDs[c.OwnerID]; !ok {
			return false
		}
	}
	if len(s.WorkspaceIDs) > 0 {
		if _, ok := s.WorkspaceIDs[c.WorkspaceID]; !ok {
			return false
		}
	}
	if len(s.BuildIDs) > 0 {
		if _, ok := s.BuildIDs[c.BuildID]; !ok {
			return false
		}
	}
	return true
}

// Build is the small Coder build shape needed for race checks.
type Build struct {
	ID          string `json:"id"`
	WorkspaceID string `json:"workspace_id"`
	Transition  string `json:"transition"`
	Status      string `json:"status"`
}

type Source interface {
	Candidates(ctx context.Context) (Snapshot, error)
}

type Coder interface {
	LatestBuild(ctx context.Context, workspaceID string) (Build, error)
	Stop(ctx context.Context, workspaceID, expectedBuildID string) (string, error)
}

// Verifier is the protected W2 secondary check/stop-intent endpoint.
type Verifier interface {
	Verify(ctx context.Context, c Candidate) (Verification, error)
}

type Observer interface {
	PodsGone(ctx context.Context, namespace, workspaceID, buildID string) (bool, error)
}

type State string

const (
	StateSkipped   State = "skipped"
	StateConverted State = "converted_to_base"
	StateStopping  State = "stopping"
	StateStopped   State = "stopped"
	StateFailed    State = "failed"
)

type Status struct {
	WorkspaceID   string    `json:"workspace_id"`
	BuildID       string    `json:"build_id"`
	ReservationID string    `json:"reservation_id"`
	State         State     `json:"state"`
	StopBuildID   string    `json:"stop_build_id,omitempty"`
	Error         string    `json:"error,omitempty"`
	UpdatedAt     time.Time `json:"updated_at"`
}

var (
	ErrDisabled = errors.New("expiry stopping is disabled")
	ErrStale    = errors.New("candidate build is no longer current")
	ErrRenewed  = errors.New("temporary lease was renewed")
)

type Processor struct {
	Source   Source
	Coder    Coder
	Verifier Verifier
	Observer Observer
	Scope    Scope
	Enabled  bool
	Now      func() time.Time

	mu     sync.Mutex
	states map[string]Status
}

func (p *Processor) now() time.Time {
	if p.Now != nil {
		return p.Now()
	}
	return time.Now()
}

func (p *Processor) setStatus(c Candidate, state State, stopBuild string, err error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.states == nil {
		p.states = map[string]Status{}
	}
	s := Status{WorkspaceID: c.WorkspaceID, BuildID: c.BuildID, ReservationID: c.ReservationID,
		State: state, StopBuildID: stopBuild, UpdatedAt: p.now()}
	if err != nil {
		s.Error = err.Error()
	}
	p.states[c.Identity()] = s
}

func (p *Processor) Statuses() []Status {
	p.mu.Lock()
	defer p.mu.Unlock()
	out := make([]Status, 0, len(p.states))
	for _, s := range p.states {
		out = append(out, s)
	}
	return out
}

func (p *Processor) isStopping(c Candidate) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	s, ok := p.states[c.Identity()]
	return ok && (s.State == StateStopping || s.State == StateStopped)
}

// Reconcile processes one W2 discovery snapshot. Disabled is the default.
func (p *Processor) Reconcile(ctx context.Context) ([]Status, error) {
	if !p.Enabled {
		return p.Statuses(), ErrDisabled
	}
	if p.Source == nil || p.Coder == nil || p.Observer == nil || p.Verifier == nil {
		return nil, errors.New("expiry processor is not fully configured")
	}
	snap, err := p.Source.Candidates(ctx)
	if err != nil {
		return nil, fmt.Errorf("read expiry candidates: %w", err)
	}
	now := p.now()
	for _, c := range snap.Candidates {
		if c.ExpiresAt.After(now) {
			p.setStatus(c, StateSkipped, "", ErrRenewed)
			continue
		}
		if err := c.Validate(); err != nil {
			p.setStatus(c, StateFailed, "", err)
			continue
		}
		if !p.Scope.Allows(c) {
			p.setStatus(c, StateSkipped, "", errors.New("candidate is outside the expiry pilot scope"))
			continue
		}
		if p.isStopping(c) {
			gone, err := p.Observer.PodsGone(ctx, c.Namespace, c.WorkspaceID, c.BuildID)
			if err != nil {
				p.setStatus(c, StateFailed, "", err)
				continue
			}
			if gone {
				p.setStatus(c, StateStopped, "", nil)
			}
			continue
		}
		decision, err := p.Verifier.Verify(ctx, c)
		if err != nil {
			p.setStatus(c, StateFailed, "", fmt.Errorf("verify expiry candidate: %w", err))
			continue
		}
		if err := decision.Validate(c); err != nil {
			p.setStatus(c, StateFailed, "", err)
			continue
		}
		switch decision.Action {
		case "converted":
			p.setStatus(c, StateConverted, "", nil)
			continue
		case "renewed":
			p.setStatus(c, StateSkipped, "", ErrRenewed)
			continue
		case "stale":
			p.setStatus(c, StateSkipped, "", ErrStale)
			continue
		case "no_op":
			p.setStatus(c, StateSkipped, "", nil)
			continue
		case "stop":
			// continue below
		default:
			p.setStatus(c, StateFailed, "", fmt.Errorf("unexpected verification action %q", decision.Action))
			continue
		}
		if decision.SpecRevision != 0 && decision.SpecRevision != c.SpecRevision {
			p.setStatus(c, StateSkipped, "", ErrStale)
			continue
		}
		if decision.BuildID != "" && decision.BuildID != c.BuildID {
			p.setStatus(c, StateSkipped, "", ErrStale)
			continue
		}
		if decision.OwnerID != "" && decision.OwnerID != c.OwnerID {
			p.setStatus(c, StateSkipped, "", ErrStale)
			continue
		}
		if decision.Namespace != "" {
			c.Namespace = decision.Namespace
		}
		if decision.ExpiresAt.After(p.now()) {
			p.setStatus(c, StateSkipped, "", ErrRenewed)
			continue
		}
		latest, err := p.Coder.LatestBuild(ctx, c.WorkspaceID)
		if err != nil {
			p.setStatus(c, StateFailed, "", err)
			continue
		}
		if latest.ID != c.BuildID {
			p.setStatus(c, StateSkipped, "", ErrStale)
			continue
		}
		// Re-check immediately before the write; a renewal racing this check is
		// handled by W2's verification and the recorded stop build remains visible.
		if c.ExpiresAt.After(p.now()) {
			p.setStatus(c, StateSkipped, "", ErrRenewed)
			continue
		}
		stopBuild, err := p.Coder.Stop(ctx, c.WorkspaceID, c.BuildID)
		if err != nil {
			p.setStatus(c, StateFailed, "", err)
			continue
		}
		p.setStatus(c, StateStopping, stopBuild, nil)
		gone, err := p.Observer.PodsGone(ctx, c.Namespace, c.WorkspaceID, c.BuildID)
		if err != nil {
			p.setStatus(c, StateStopping, stopBuild, err)
			continue
		}
		if gone {
			p.setStatus(c, StateStopped, stopBuild, nil)
		}
	}
	return p.Statuses(), nil
}
