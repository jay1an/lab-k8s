// Package offboard implements the default-off, single-account exchange
// revocation executor. It stops only Coder workspaces that provably mount the
// configured exchange claim after the revoked generation is effective in the
// admission namespace; it never deletes PVCs, DaemonSet/DAV objects or Home
// data and never disables shared builder identities.
package offboard

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"regexp"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/expiry"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

var ErrDisabled = errors.New("exchange offboarding is disabled")

var (
	uuidPattern    = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	storagePattern = regexp.MustCompile(`^[0-9a-f]{32}$`)
)

type Policy interface {
	DesiredState(ctx context.Context, revisionAfter int64) (policy.DesiredState, error)
}

type Kube interface {
	GetObject(ctx context.Context, r kube.Resource, namespace, name string) (map[string]any, bool, error)
	ListObjects(ctx context.Context, r kube.Resource, namespace, labelSelector string) ([]map[string]any, error)
}

type Coder interface {
	Workspace(ctx context.Context, workspaceID string) (expiry.Workspace, error)
	expiry.Coder
	SuspendUser(ctx context.Context, userID string) (string, error)
	UserStatus(ctx context.Context, userID string) (string, error)
}

type Store interface {
	Load(ctx context.Context) (State, error)
	Save(ctx context.Context, state State) error
}

type Executor struct {
	Policy  Policy
	Kube    Kube
	Coder   Coder
	Store   Store
	Enabled bool

	// Single trusted binding. OwnerID and StorageID are required; Namespace,
	// when set, must equal coder-u-<OwnerID>.
	OwnerID   string
	StorageID string
	Namespace string

	Identity      string
	LeaseDuration time.Duration
	BaseBackoff   time.Duration
	MaxBackoff    time.Duration
	Now           func() time.Time
	Logger        *slog.Logger

	mu sync.Mutex
}

// Validate checks the single-account configuration before a process starts;
// the executor remains disabled unless Enabled is explicitly true.
func (e *Executor) Validate() error { return e.validate() }

func (e *Executor) validate() error {
	if e.Policy == nil || e.Kube == nil || e.Coder == nil || e.Store == nil {
		return errors.New("exchange offboard executor is not fully configured")
	}
	if !uuidPattern.MatchString(e.OwnerID) {
		return errors.New("exchange offboard owner must be one canonical UUID")
	}
	if !storagePattern.MatchString(e.StorageID) {
		return errors.New("exchange offboard storage id must be 32 lowercase hex characters")
	}
	expected := userNamespaceFor(e.OwnerID)
	if e.Namespace != "" && e.Namespace != expected {
		return fmt.Errorf("exchange offboard namespace must be %s", expected)
	}
	return nil
}

func (e *Executor) applyLease(state *State, now time.Time) {
	if e.Identity != "" {
		duration := e.LeaseDuration
		if duration <= 0 {
			duration = 2 * time.Minute
		}
		state.LeaseHolder, state.LeaseUntil = e.Identity, now.Add(duration)
	}
}

// Reconcile is the default-off single-account executor. It confirms the
// revoked generation is live in the namespace annotations used by admission
// before listing or stopping anything.
func (e *Executor) Reconcile(ctx context.Context) ([]Status, error) {
	if !e.Enabled {
		return nil, ErrDisabled
	}
	if err := e.validate(); err != nil {
		return nil, err
	}
	e.mu.Lock()
	defer e.mu.Unlock()
	now := e.now()
	state, err := e.Store.Load(ctx)
	if err != nil {
		return nil, fmt.Errorf("load exchange offboard state: %w", err)
	}
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	if e.Identity != "" && state.LeaseUntil.After(now) && state.LeaseHolder != "" && state.LeaseHolder != e.Identity {
		return e.result(state, "lease-held", "another offboard holder has the state lease", now, nil)
	}
	e.applyLease(&state, now)
	kind, unchanged, err := e.reconcileOwner(ctx, &state, now)
	if err != nil {
		kind = "blocked"
		state.LastError = err.Error()
	}

	// Avoid rewriting the same idle binding every polling cycle.
	if !unchanged {
		state.UpdatedAt = now
		if saveErr := e.Store.Save(ctx, state); saveErr != nil {
			err = errors.Join(err, fmt.Errorf("save exchange offboard state: %w", saveErr))
			kind, state.LastError = "blocked", err.Error()
		}
	}
	return e.result(state, kind, state.LastError, now, err)
}

func (e *Executor) reconcileOwner(ctx context.Context, state *State, now time.Time) (kind string, unchanged bool, err error) {
	ds, err := e.Policy.DesiredState(ctx, 0)
	if err != nil {
		return "", false, fmt.Errorf("fetch desired state: %w", err)
	}
	user, found, err := findOwner(ds, e.OwnerID)
	if err != nil {
		return "", false, err
	}
	if !found {
		*state = e.freshState(policy.User{}, now)
		return "not-bound", false, nil
	}
	ex := user.Exchange
	if ex == nil || ex.Phase != "revoked" || ex.StorageID != e.StorageID || ex.Claim != "exchange-"+e.StorageID {
		// Reauthorization invalidates stopped builds, backoff and suspension evidence.
		if state.sameEvent(e, ex) && state.LastError == "" {
			return "not-revoked", true, nil
		}
		*state = e.freshState(user, now)
		return "not-revoked", false, nil
	}
	if user.Namespace != userNamespaceFor(e.OwnerID) {
		return "", false, errors.New("exchange offboard binding namespace does not match the configured owner")
	}
	if ex.Generation < 1 {
		return "", false, errors.New("exchange offboard binding has no positive generation")
	}
	if !state.sameEvent(e, ex) {
		*state = e.freshState(user, now)
	}
	ready, err := e.admissionReady(ctx, user)
	if err != nil {
		return "", false, err
	}
	if !ready {
		state.LastError = "revoked generation is not yet effective in namespace admission annotations"
		return "waiting-admission", false, nil
	}
	state.LastError = ""
	e.ensureAccountSuspended(ctx, state, user, now)
	if err := e.processWorkspaces(ctx, state, user, now); err != nil {
		return "", false, err
	}
	kind, lastError := state.summary()
	state.LastError = lastError
	return kind, false, nil
}

func findOwner(ds policy.DesiredState, ownerID string) (policy.User, bool, error) {
	var found policy.User
	count := 0
	for _, user := range ds.Users {
		if user.UserID == ownerID {
			found = user
			count++
		}
	}
	if count > 1 {
		return policy.User{}, false, errors.New("desired state contains duplicate rows for the offboard owner")
	}
	return found, count == 1, nil
}
