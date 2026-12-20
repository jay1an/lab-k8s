// Package offboard implements the default-off, single-account exchange
// revocation executor. It stops only Coder workspaces that provably mount the
// configured exchange claim after the revoked generation is effective in the
// admission namespace; it never deletes PVCs, DaemonSet/DAV objects or Home
// data and never disables shared builder identities.
package offboard

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/expiry"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

var ErrDisabled = errors.New("exchange offboarding is disabled")

var (
	uuidPattern    = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
	storagePattern = regexp.MustCompile(`^[0-9a-f]{32}$`)
)

const (
	StateStopped  = "stopped"
	StateStopping = "stopping"
	StateBlocked  = "blocked"
	StateFailed   = "failed"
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
	Stop(ctx context.Context, workspaceID, expectedBuildID string) (string, error)
	SuspendUser(ctx context.Context, userID string) (string, error)
	UserStatus(ctx context.Context, userID string) (string, error)
}

type Store interface {
	Load(ctx context.Context) (State, error)
	Save(ctx context.Context, state State) error
}

// AccountState is the optional whole-account suspension result. Exchange-only
// revocation leaves it unset and never calls SuspendUser.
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

// Status is the visible result of one reconcile. Workspaces are sorted by
// workspace/build; leftover lists name DAV/bootstrap/unknown objects that were
// observed but deliberately not stopped.
type Status struct {
	OwnerID            string           `json:"owner_id"`
	StorageID          string           `json:"storage_id"`
	Generation         int64            `json:"generation,omitempty"`
	Phase              string           `json:"phase,omitempty"`
	State              string           `json:"state"`
	Account            AccountState     `json:"account,omitempty"`
	Workspaces         []WorkspaceState `json:"workspaces,omitempty"`
	DAVLeftovers       []string         `json:"dav_leftovers,omitempty"`
	BootstrapLeftovers []string         `json:"bootstrap_leftovers,omitempty"`
	UnknownLeftovers   []string         `json:"unknown_leftovers,omitempty"`
	LastError          string           `json:"last_error,omitempty"`
	ObservedAt         time.Time        `json:"observed_at"`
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
	expected := "coder-u-" + e.OwnerID
	if e.Namespace != "" && e.Namespace != expected {
		return fmt.Errorf("exchange offboard namespace must be %s", expected)
	}
	if e.LeaseDuration <= 0 {
		e.LeaseDuration = 2 * time.Minute
	}
	return nil
}

func (e *Executor) applyLease(state *State, now time.Time) {
	if e.Identity != "" {
		state.LeaseHolder, state.LeaseUntil = e.Identity, now.Add(e.LeaseDuration)
	}
}

func freshState(e *Executor, user policy.User, now time.Time) State {
	state := State{Version: 1, OwnerID: e.OwnerID, StorageID: e.StorageID,
		Workspaces: map[string]WorkspaceState{}, UpdatedAt: now}
	if user.Exchange != nil {
		state.Claim = user.Exchange.Claim
		state.Generation = user.Exchange.Generation
		state.Phase = user.Exchange.Phase
	}
	return state
}

func workspaceKey(workspaceID, buildID string) string { return workspaceID + "/" + buildID }

func (e *Executor) status(state State, kind, lastError string, now time.Time) Status {
	st := Status{OwnerID: e.OwnerID, StorageID: e.StorageID, Generation: state.Generation,
		Phase: state.Phase, State: kind, Account: state.Account,
		DAVLeftovers:       append([]string(nil), state.DAVLeftovers...),
		BootstrapLeftovers: append([]string(nil), state.BootstrapLeftovers...),
		UnknownLeftovers:   append([]string(nil), state.UnknownLeftovers...),
		LastError:          lastError, ObservedAt: now}
	for _, ws := range state.Workspaces {
		st.Workspaces = append(st.Workspaces, ws)
	}
	sort.Slice(st.Workspaces, func(i, j int) bool {
		if st.Workspaces[i].WorkspaceID != st.Workspaces[j].WorkspaceID {
			return st.Workspaces[i].WorkspaceID < st.Workspaces[j].WorkspaceID
		}
		return st.Workspaces[i].BuildID < st.Workspaces[j].BuildID
	})
	return st
}

func (e *Executor) logStatus(st Status) {
	if e.Logger == nil {
		return
	}
	e.Logger.Info("exchange offboard status", "owner", st.OwnerID, "storage", st.StorageID,
		"state", st.State, "error", st.LastError, "workspaces", len(st.Workspaces),
		"dav_leftovers", len(st.DAVLeftovers), "bootstrap_leftovers", len(st.BootstrapLeftovers),
		"unknown_leftovers", len(st.UnknownLeftovers))
	if st.Account.LastError != "" {
		e.Logger.Warn("exchange offboard account suspend failed", "owner", st.OwnerID, "error", st.Account.LastError)
	}
	for _, ws := range st.Workspaces {
		if ws.LastError != "" {
			e.Logger.Warn("exchange offboard workspace blocked", "owner", st.OwnerID,
				"workspace", ws.WorkspaceID, "build", ws.BuildID, "state", ws.State, "error", ws.LastError)
		}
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
		st := e.status(state, "lease-held", "another offboard holder has the state lease", now)
		e.logStatus(st)
		return []Status{st}, nil
	}
	if e.Identity != "" {
		state.LeaseHolder, state.LeaseUntil = e.Identity, now.Add(e.LeaseDuration)
	}
	fail := func(err error) ([]Status, error) {
		state.LastError = err.Error()
		state.UpdatedAt = now
		_ = e.Store.Save(ctx, state)
		st := e.status(state, "blocked", err.Error(), now)
		e.logStatus(st)
		return []Status{st}, err
	}
	ds, err := e.Policy.DesiredState(ctx, 0)
	if err != nil {
		return fail(fmt.Errorf("fetch desired state: %w", err))
	}
	user, found, err := findOwner(ds, e.OwnerID)
	if err != nil {
		return fail(err)
	}
	if !found {
		state = freshState(e, policy.User{}, now)
		e.applyLease(&state, now)
		state.UpdatedAt = now
		if err := e.Store.Save(ctx, state); err != nil {
			return fail(err)
		}
		st := e.status(state, "not-bound", "", now)
		e.logStatus(st)
		return []Status{st}, nil
	}
	ex := user.Exchange
	if ex == nil || ex.Phase != "revoked" || ex.StorageID != e.StorageID || ex.Claim != "exchange-"+e.StorageID {
		// A ready/pending/new-generation binding supersedes old stop state; old
		// generation must never cause a stop after reauthorization.
		if state.OwnerID != e.OwnerID || state.StorageID != e.StorageID || state.Generation != int64OrZero(ex) || state.Phase != phaseOrEmpty(ex) {
			state = freshState(e, user, now)
			e.applyLease(&state, now)
			state.UpdatedAt = now
			if err := e.Store.Save(ctx, state); err != nil {
				return fail(err)
			}
		}
		st := e.status(state, "not-revoked", "", now)
		e.logStatus(st)
		return []Status{st}, nil
	}
	if user.Namespace != "coder-u-"+e.OwnerID || (e.Namespace != "" && e.Namespace != user.Namespace) {
		return fail(errors.New("exchange offboard binding namespace does not match the configured owner"))
	}
	if ex.Generation < 1 {
		return fail(errors.New("exchange offboard binding has no positive generation"))
	}
	// Reset only when this is a new revocation event; same-event replay keeps
	// attempt/backoff/stopped evidence.
	if state.OwnerID != e.OwnerID || state.StorageID != e.StorageID || state.Generation != ex.Generation ||
		state.Phase != "revoked" || state.Claim != ex.Claim {
		state = freshState(e, user, now)
		e.applyLease(&state, now)
	}
	// The phase/generation in the live namespace annotations is exactly what
	// admission reads. Do not stop if the controller has not published revocation.
	ns, found, err := e.Kube.GetObject(ctx, project.NamespaceResource, "", user.Namespace)
	if err != nil {
		return fail(fmt.Errorf("read exchange namespace: %w", err))
	}
	if !found {
		return fail(errors.New("exchange offboard namespace is missing"))
	}
	if !namespaceRevocationEffective(ns, ex) {
		state.LastError = "revoked generation is not yet effective in namespace admission annotations"
		state.UpdatedAt = now
		if err := e.Store.Save(ctx, state); err != nil {
			return fail(err)
		}
		st := e.status(state, "waiting-admission", state.LastError, now)
		e.logStatus(st)
		return []Status{st}, nil
	}
	state.LastError = ""
	if err := bindingEvidencePresent(ex); err != nil {
		return fail(err)
	}
	if err := namespaceVolumeEvidence(ns, ex); err != nil {
		return fail(err)
	}
	if err := e.verifyRealVolume(ctx, user, ex); err != nil {
		return fail(err)
	}
	// Account-wide suspension requires the explicit Policy fact and the
	// independently re-checked same binding/volume. Global status alone never
	// invents that fact; exchange-only revocation only stops workspaces.
	e.ensureAccountSuspended(ctx, &state, user, ex, now)
	pods, err := e.Kube.ListObjects(ctx, project.PodResource, user.Namespace, "")
	if err != nil {
		return fail(fmt.Errorf("list exchange namespace pods: %w", err))
	}
	targets, dav, bootstrap, unknown := e.classifyPods(pods, user, ex)
	state.DAVLeftovers = dav
	state.BootstrapLeftovers = bootstrap
	state.UnknownLeftovers = unknown
	// Verify previously observed stopping states that no longer have a Pod.
	targetKeys := map[string]bool{}
	for _, target := range targets {
		targetKeys[workspaceKey(target.WorkspaceID, target.BuildID)] = true
	}
	for key, ws := range state.Workspaces {
		if targetKeys[key] {
			continue
		}
		if ws.State != StateStopped {
			e.reconcileAbsent(ctx, &state, ws, now)
		}
	}
	sort.Slice(targets, func(i, j int) bool {
		if targets[i].WorkspaceID != targets[j].WorkspaceID {
			return targets[i].WorkspaceID < targets[j].WorkspaceID
		}
		return targets[i].BuildID < targets[j].BuildID
	})
	for _, target := range targets {
		e.processTarget(ctx, &state, target, now, ex)
	}
	state.UpdatedAt = now
	state.LastError = ""
	if state.Account.LastError != "" {
		state.LastError = state.Account.LastError
	}
	for _, ws := range state.Workspaces {
		if state.LastError == "" && ws.LastError != "" {
			state.LastError = ws.LastError
		}
	}
	if err := e.Store.Save(ctx, state); err != nil {
		return fail(fmt.Errorf("save exchange offboard state: %w", err))
	}
	stateKind := "observed"
	if len(state.Workspaces) > 0 {
		stateKind = "complete"
		for _, ws := range state.Workspaces {
			if ws.State == StateFailed || ws.State == StateBlocked {
				stateKind = "blocked"
				break
			}
			if ws.State != StateStopped {
				stateKind = "running"
			}
		}
	}
	st := e.status(state, stateKind, state.LastError, now)
	e.logStatus(st)
	return []Status{st}, nil
}

func int64OrZero(ex *policy.ExchangeProjection) int64 {
	if ex == nil {
		return 0
	}
	return ex.Generation
}

func phaseOrEmpty(ex *policy.ExchangeProjection) string {
	if ex == nil {
		return ""
	}
	return ex.Phase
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

func namespaceRevocationEffective(ns map[string]any, ex *policy.ExchangeProjection) bool {
	meta := nestedMap(ns, "metadata")
	ann := stringMap(meta["annotations"])
	return ann[project.ExchangePhaseAnno] == "revoked" &&
		ann[project.ExchangeStorageAnno] == ex.StorageID &&
		ann[project.ExchangeClaimAnno] == ex.Claim &&
		ann[project.ExchangeGenerationAnno] == strconv.FormatInt(ex.Generation, 10)
}

func namespaceVolumeEvidence(ns map[string]any, ex *policy.ExchangeProjection) error {
	ann := stringMap(nestedMap(ns, "metadata")["annotations"])
	if ann[project.ExchangePVCUIDAnno] == "" || ann[project.ExchangeVolumeHandleAnno] == "" {
		return errors.New("namespace lacks PVC UID or volume handle evidence")
	}
	if ann[project.ExchangePVCUIDAnno] != ex.PVCUID || ann[project.ExchangeVolumeHandleAnno] != ex.VolumeHandle {
		return errors.New("namespace PVC UID/volume handle disagrees with Policy evidence")
	}
	return nil
}

func namespaceRevoked(ns map[string]any, ex *policy.ExchangeProjection) bool {
	return namespaceRevocationEffective(ns, ex) && namespaceVolumeEvidence(ns, ex) == nil
}

func bindingEvidencePresent(ex *policy.ExchangeProjection) error {
	if ex == nil {
		return errors.New("exchange binding is missing")
	}
	if ex.StorageID == "" || ex.Claim != "exchange-"+ex.StorageID || ex.Generation < 1 ||
		!uuidPattern.MatchString(ex.PVCUID) || !strings.HasPrefix(ex.VolumeHandle, "pvc-") {
		return errors.New("exchange binding lacks valid PVC UID or volume handle evidence")
	}
	return nil
}

func (e *Executor) verifyRealVolume(ctx context.Context, user policy.User, ex *policy.ExchangeProjection) error {
	if err := bindingEvidencePresent(ex); err != nil {
		return err
	}
	pvc, found, err := e.Kube.GetObject(ctx, project.PVClaimResource, user.Namespace, ex.Claim)
	if err != nil {
		return fmt.Errorf("read real exchange PVC: %w", err)
	}
	if !found {
		return errors.New("real exchange PVC is missing")
	}
	meta := nestedMap(pvc, "metadata")
	spec := nestedMap(pvc, "spec")
	labels := stringMap(meta["labels"])
	annotations := stringMap(meta["annotations"])
	if stringValue(meta["uid"]) != ex.PVCUID {
		return errors.New("real exchange PVC UID disagrees with Policy/namespace evidence")
	}
	if labels[project.OwnerIDLabel] != user.UserID {
		return errors.New("real exchange PVC owner disagrees with the configured owner")
	}
	if annotations[project.ExchangeEnabledAnno] != "true" ||
		annotations[project.StorageIDLabel] != ex.StorageID ||
		annotations[project.ExchangeStorageAnno] != ex.StorageID {
		return errors.New("real exchange PVC annotations disagree with the revocation binding")
	}
	creationRaw := annotations[project.BootstrapGenerationLabel]
	creationGeneration, parseErr := strconv.ParseInt(creationRaw, 10, 64)
	if parseErr != nil || creationGeneration < 1 || ex.Generation < 2 || creationGeneration >= ex.Generation {
		return errors.New("real exchange PVC creation generation is future, missing, or not older than the revocation events")
	}
	if stringValue(spec["storageClassName"]) != project.ExchangeStorageClass ||
		!containsString(spec["accessModes"], "ReadWriteMany") ||
		(spec["volumeMode"] != nil && stringValue(spec["volumeMode"]) != "Filesystem") ||
		spec["dataSource"] != nil || spec["selector"] != nil || !exchangeCapacity(spec) {
		return errors.New("real exchange PVC class/mode/capacity is not the trusted binding")
	}
	pvName := stringValue(spec["volumeName"])
	if !strings.HasPrefix(pvName, "pvc-") {
		return errors.New("real exchange PVC is not bound to a dynamic pvc-* PV")
	}
	pv, found, err := e.Kube.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil {
		return fmt.Errorf("read real exchange PV: %w", err)
	}
	if !found {
		return errors.New("real exchange PV is missing")
	}
	pvSpec := nestedMap(pv, "spec")
	claimRef := nestedMap(pvSpec, "claimRef")
	csi := nestedMap(pvSpec, "csi")
	if stringValue(claimRef["namespace"]) != user.Namespace || stringValue(claimRef["name"]) != ex.Claim ||
		stringValue(claimRef["uid"]) != ex.PVCUID {
		return errors.New("real exchange PV claimRef UID/name/namespace disagrees with the binding")
	}
	if stringValue(pvSpec["storageClassName"]) != project.ExchangeStorageClass ||
		stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" ||
		!containsString(pvSpec["accessModes"], "ReadWriteMany") ||
		stringValue(csi["driver"]) != "driver.longhorn.io" ||
		stringValue(csi["volumeHandle"]) != ex.VolumeHandle ||
		!exchangeCapacity(pvSpec) {
		return errors.New("real exchange PV class/Retain/handle/capacity disagrees with the binding")
	}
	return nil
}

func exchangeCapacity(spec map[string]any) bool {
	for _, m := range []map[string]any{
		nestedMap(nestedMap(spec, "resources"), "requests"),
		nestedMap(spec, "capacity"),
	} {
		if q := stringValue(m["storage"]); q != "" {
			parsed, err := project.ParseMemoryBytes(q)
			return err == nil && parsed == 10<<30
		}
	}
	return false
}

func containsString(values any, want string) bool {
	items, _ := values.([]any)
	for _, item := range items {
		if stringValue(item) == want {
			return true
		}
	}
	return false
}

func (e *Executor) confirmWrite(ctx context.Context, state *State, expected *policy.ExchangeProjection, requireSuspend bool) error {
	if e.Identity != "" && (state.LeaseHolder != e.Identity || !state.LeaseUntil.After(e.now())) {
		return errors.New("exchange offboard state lease was lost")
	}
	ds, err := e.Policy.DesiredState(ctx, 0)
	if err != nil {
		return fmt.Errorf("re-read Policy before write: %w", err)
	}
	user, found, err := findOwner(ds, e.OwnerID)
	if err != nil {
		return err
	}
	if !found || user.Exchange == nil {
		return errors.New("revocation binding disappeared before write")
	}
	current := user.Exchange
	if current.StorageID != expected.StorageID || current.Claim != expected.Claim ||
		current.Generation != expected.Generation || current.PVCUID != expected.PVCUID ||
		current.VolumeHandle != expected.VolumeHandle || current.Phase != "revoked" {
		return errors.New("revocation generation or binding changed before write")
	}
	if requireSuspend && !current.FullAccountDisabled {
		return errors.New("full-account-disabled fact was withdrawn before account suspension")
	}
	if user.Namespace != "coder-u-"+e.OwnerID {
		return errors.New("owner namespace changed before write")
	}
	ns, found, err := e.Kube.GetObject(ctx, project.NamespaceResource, "", user.Namespace)
	if err != nil {
		return fmt.Errorf("re-read namespace before write: %w", err)
	}
	if !found || !namespaceRevocationEffective(ns, current) {
		return errors.New("revoked generation is not effective in admission annotations before write")
	}
	if err := namespaceVolumeEvidence(ns, current); err != nil {
		return fmt.Errorf("namespace volume evidence before write: %w", err)
	}
	if err := e.verifyRealVolume(ctx, user, current); err != nil {
		return fmt.Errorf("recheck volume evidence before write: %w", err)
	}
	return nil
}

type offboardTarget struct {
	WorkspaceID string
	BuildID     string
	PodNames    []string
	PodUIDs     []string
}

func podClaimNames(pod map[string]any) []string {
	var out []string
	volumes, _ := nestedMap(pod, "spec")["volumes"].([]any)
	for _, raw := range volumes {
		volume, _ := raw.(map[string]any)
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		if claim := stringValue(pvc["claimName"]); claim != "" {
			out = append(out, claim)
		}
	}
	return out
}

func hasClaim(pod map[string]any, claim string) bool {
	for _, name := range podClaimNames(pod) {
		if name == claim {
			return true
		}
	}
	return false
}

func (e *Executor) classifyPods(pods []map[string]any, user policy.User, ex *policy.ExchangeProjection) ([]offboardTarget, []string, []string, []string) {
	targets := map[string]*offboardTarget{}
	var dav, bootstrap, unknown []string
	for _, pod := range pods {
		if !hasClaim(pod, ex.Claim) {
			continue
		}
		meta := nestedMap(pod, "metadata")
		name := stringValue(meta["name"])
		namespace := stringValue(meta["namespace"])
		labels := stringMap(meta["labels"])
		app := labels[project.DAVAppLabel]
		if app == project.DAVAppValue {
			dav = append(dav, namespace+"/"+name)
			continue
		}
		if app == project.ExchangeBootstrapAppValue {
			bootstrap = append(bootstrap, namespace+"/"+name)
			continue
		}
		owner := labels[project.OwnerIDLabel]
		workspaceID := labels[project.WorkspaceIDLabel]
		buildID := labels["lab.example/build-id"]
		if owner != e.OwnerID || owner != user.UserID || namespace != user.Namespace ||
			!uuidPattern.MatchString(workspaceID) || !uuidPattern.MatchString(buildID) {
			unknown = append(unknown, namespace+"/"+name)
			continue
		}
		key := workspaceKey(workspaceID, buildID)
		target := targets[key]
		if target == nil {
			target = &offboardTarget{WorkspaceID: workspaceID, BuildID: buildID}
			targets[key] = target
		}
		target.PodNames = append(target.PodNames, name)
		target.PodUIDs = append(target.PodUIDs, stringValue(meta["uid"]))
	}
	out := make([]offboardTarget, 0, len(targets))
	for _, target := range targets {
		sort.Strings(target.PodNames)
		sort.Strings(target.PodUIDs)
		out = append(out, *target)
	}
	sort.Strings(dav)
	sort.Strings(bootstrap)
	sort.Strings(unknown)
	return out, dav, bootstrap, unknown
}

func (e *Executor) ensureAccountSuspended(ctx context.Context, state *State, user policy.User, ex *policy.ExchangeProjection, now time.Time) {
	if !ex.FullAccountDisabled {
		if user.Status == "suspended" {
			// Preserve the independent global status without inventing the
			// explicit Keycloak full-account-disabled fact.
			state.Account.State = "global-suspended"
		} else {
			state.Account.State = "not-disabled"
		}
		return
	}
	if state.Account.State == "suspended" {
		return
	}
	if state.Account.NextAttempt.After(now) {
		return
	}
	if err := e.confirmWrite(ctx, state, ex, true); err != nil {
		state.Account.Attempt++
		state.Account.State = "failed"
		state.Account.NextAttempt = e.backoff(state.Account.Attempt, now)
		state.Account.LastError = err.Error()
		state.Account.UpdatedAt = now
		return
	}
	status, err := e.Coder.SuspendUser(ctx, e.OwnerID)
	if err == nil && status != "suspended" {
		err = fmt.Errorf("coder suspend returned status %q", status)
	}
	if err == nil {
		readback, readErr := e.Coder.UserStatus(ctx, e.OwnerID)
		if readErr != nil {
			err = fmt.Errorf("read back Coder user status: %w", readErr)
		} else if readback != "suspended" {
			err = fmt.Errorf("Coder user status readback is %q", readback)
		}
	}
	if err != nil {
		state.Account.Attempt++
		state.Account.State = "failed"
		state.Account.NextAttempt = e.backoff(state.Account.Attempt, now)
		state.Account.LastError = err.Error()
		state.Account.UpdatedAt = now
		return
	}
	state.Account.State = "suspended"
	state.Account.Attempt = 0
	state.Account.NextAttempt = time.Time{}
	state.Account.LastError = ""
	state.Account.UpdatedAt = now
}

func (e *Executor) workspaceState(key string, state *State) WorkspaceState {
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	ws, ok := state.Workspaces[key]
	if !ok {
		ws = WorkspaceState{WorkspaceID: strings.SplitN(key, "/", 2)[0], BuildID: strings.SplitN(key, "/", 2)[1]}
	}
	return ws
}

func (e *Executor) setWorkspace(state *State, ws WorkspaceState, now time.Time) {
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	ws.UpdatedAt = now
	state.Workspaces[workspaceKey(ws.WorkspaceID, ws.BuildID)] = ws
}

func (e *Executor) processTarget(ctx context.Context, state *State, target offboardTarget, now time.Time, ex *policy.ExchangeProjection) {
	key := workspaceKey(target.WorkspaceID, target.BuildID)
	ws := e.workspaceState(key, state)
	if ws.NextAttempt.After(now) {
		state.Workspaces[key] = ws
		return
	}
	workspace, err := e.Coder.Workspace(ctx, target.WorkspaceID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("read Coder workspace: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.ID != "" && workspace.ID != target.WorkspaceID {
		e.blockWorkspace(&ws, now, "Coder workspace ID does not match the Pod")
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.OwnerID != e.OwnerID {
		e.blockWorkspace(&ws, now, "Coder workspace owner does not match the offboard owner")
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.LatestBuild == nil || workspace.LatestBuild.ID != target.BuildID {
		e.blockWorkspace(&ws, now, "workspace latest build is not the mounting Pod build")
		e.setWorkspace(state, ws, now)
		return
	}
	ws.PodUIDs = target.PodUIDs
	switch workspace.LatestBuild.Status {
	case "stopped":
		ws.State = StateBlocked
		ws.LastError = "old workspace Pod still mounts the revoked exchange claim after stopped"
		ws.NextAttempt = e.backoff(ws.Attempt+1, now)
		e.setWorkspace(state, ws, now)
		return
	case "stopping":
		ws.State = StateStopping
		ws.LastError = "workspace stop is in progress"
		ws.NextAttempt = e.backoff(ws.Attempt+1, now)
		e.setWorkspace(state, ws, now)
		return
	case "failed", "deleted":
		ws.State = StateBlocked
		ws.LastError = "workspace build is " + workspace.LatestBuild.Status + " but its Pod still mounts the claim"
		e.setWorkspace(state, ws, now)
		return
	case "running", "starting", "pending", "":
		// stop eligible
	default:
		e.blockWorkspace(&ws, now, "unknown Coder build status "+workspace.LatestBuild.Status)
		e.setWorkspace(state, ws, now)
		return
	}
	if err := e.confirmWrite(ctx, state, ex, false); err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("pre-write recheck failed: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	stopBuild, err := e.Coder.Stop(ctx, target.WorkspaceID, target.BuildID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("submit Coder stop: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	ws.State = StateStopping
	ws.StopBuildID = stopBuild
	ws.LastError = ""
	ws.UpdatedAt = now
	e.setWorkspace(state, ws, now)
	// Persist the fact that Coder accepted a stop before the readback; a
	// restart can then continue verification without inventing a new action.
	_ = e.Store.Save(ctx, *state)
	e.verifyAfterStop(ctx, state, ws, target, now)
}

func (e *Executor) verifyAfterStop(ctx context.Context, state *State, ws WorkspaceState, target offboardTarget, now time.Time) {
	workspace, err := e.Coder.Workspace(ctx, target.WorkspaceID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("read Coder workspace after stop: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.OwnerID != e.OwnerID || workspace.LatestBuild == nil ||
		(workspace.LatestBuild.ID != target.BuildID && workspace.LatestBuild.ID != ws.StopBuildID) {
		e.blockWorkspace(&ws, now, "workspace identity changed during stop")
		e.setWorkspace(state, ws, now)
		return
	}
	pods, err := e.Kube.ListObjects(ctx, project.PodResource, userNamespaceFor(e.OwnerID), "")
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("list Pods after stop: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	stillMounted := false
	for _, pod := range pods {
		if !hasClaim(pod, "exchange-"+e.StorageID) {
			continue
		}
		meta := nestedMap(pod, "metadata")
		labels := stringMap(meta["labels"])
		if labels[project.OwnerIDLabel] == e.OwnerID &&
			labels[project.WorkspaceIDLabel] == target.WorkspaceID &&
			labels["lab.example/build-id"] == target.BuildID {
			stillMounted = true
			break
		}
	}
	if workspace.LatestBuild.Status == "stopped" && !stillMounted {
		ws.State = StateStopped
		ws.Attempt = 0
		ws.NextAttempt = time.Time{}
		ws.LastError = ""
		ws.UpdatedAt = now
		e.setWorkspace(state, ws, now)
		return
	}
	ws.State = StateStopping
	ws.Attempt++
	ws.NextAttempt = e.backoff(ws.Attempt, now)
	if stillMounted {
		ws.LastError = "old workspace Pod is still mounted after stop"
	} else {
		ws.LastError = "Coder build is not stopped yet"
	}
	e.setWorkspace(state, ws, now)
}

func (e *Executor) reconcileAbsent(ctx context.Context, state *State, ws WorkspaceState, now time.Time) {
	workspace, err := e.Coder.Workspace(ctx, ws.WorkspaceID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("read workspace for absent Pod: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.OwnerID != e.OwnerID || workspace.LatestBuild == nil ||
		(workspace.LatestBuild.ID != ws.BuildID && workspace.LatestBuild.ID != ws.StopBuildID) {
		e.blockWorkspace(&ws, now, "workspace build changed while waiting for old Pods to disappear")
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.LatestBuild.Status == "stopped" {
		ws.State = StateStopped
		ws.Attempt = 0
		ws.NextAttempt = time.Time{}
		ws.LastError = ""
		e.setWorkspace(state, ws, now)
		return
	}
	e.blockWorkspace(&ws, now, "old Pod is absent but Coder build is still "+workspace.LatestBuild.Status)
	e.setWorkspace(state, ws, now)
}

func (e *Executor) failWorkspace(ws *WorkspaceState, now time.Time, err error) {
	ws.State = StateFailed
	ws.Attempt++
	ws.NextAttempt = e.backoff(ws.Attempt, now)
	ws.LastError = err.Error()
}

func (e *Executor) blockWorkspace(ws *WorkspaceState, now time.Time, msg string) {
	ws.State = StateBlocked
	ws.LastError = msg
	ws.UpdatedAt = now
}

func userNamespaceFor(owner string) string { return "coder-u-" + owner }

func nestedMap(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
}

func stringValue(v any) string { s, _ := v.(string); return s }

func stringMap(v any) map[string]string {
	raw, ok := v.(map[string]any)
	if !ok {
		return nil
	}
	out := make(map[string]string, len(raw))
	for k, value := range raw {
		out[k] = stringValue(value)
	}
	return out
}

// ConfigMapStore persists the executor state in the runtime namespace. The
// existing runtime Role already has configmaps get/create/update/patch.
type ConfigMapStore struct {
	Client    *kube.Client
	Namespace string
	Name      string
}

var configMapResource = kube.Resource{Version: "v1", Plural: "configmaps"}

func (s ConfigMapStore) Load(ctx context.Context) (State, error) {
	obj, found, err := s.Client.GetObject(ctx, configMapResource, s.Namespace, s.Name)
	if err != nil {
		return State{}, err
	}
	if !found {
		return State{Workspaces: map[string]WorkspaceState{}}, nil
	}
	raw := ""
	if data, ok := obj["data"].(map[string]any); ok {
		raw, _ = data["state.json"].(string)
	}
	if raw == "" {
		return State{Workspaces: map[string]WorkspaceState{}}, nil
	}
	var state State
	if err := json.Unmarshal([]byte(raw), &state); err != nil {
		return State{}, fmt.Errorf("decode offboard state: %w", err)
	}
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	return state, nil
}

func (s ConfigMapStore) Save(ctx context.Context, state State) error {
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	raw, err := json.Marshal(state)
	if err != nil {
		return err
	}
	obj := map[string]any{"apiVersion": "v1", "kind": "ConfigMap",
		"metadata": map[string]any{"name": s.Name, "namespace": s.Namespace,
			"labels": map[string]any{"app.kubernetes.io/name": "lab-runtime"}},
		"data": map[string]any{"state.json": string(raw)}}
	_, err = s.Client.ApplyObject(ctx, project.FieldManager, configMapResource, s.Namespace, s.Name, obj)
	return err
}

// MemoryStore is the restart/replay test store.
type MemoryStore struct {
	mu    sync.Mutex
	state State
}

func (m *MemoryStore) Load(context.Context) (State, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.state.Workspaces == nil {
		m.state.Workspaces = map[string]WorkspaceState{}
	}
	out := m.state
	out.Workspaces = make(map[string]WorkspaceState, len(m.state.Workspaces))
	for k, v := range m.state.Workspaces {
		out.Workspaces[k] = v
	}
	return out, nil
}

func (m *MemoryStore) Save(_ context.Context, state State) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.state = state
	return nil
}
