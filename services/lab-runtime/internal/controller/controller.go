// Package controller projects Policy's desired state into Kubernetes, reports
// NamespaceReady, and feeds real object observations back to the policy service.
//
// The write path is single-writer: main() wraps Run in a lease elector, and the
// per-namespace revision annotation is a second guard against an older snapshot
// being applied after a newer one.
package controller

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"reflect"
	"slices"
	"strconv"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/offboard"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Controller is the projection loop.
type Controller struct {
	TrainingOwners  []string
	HomeGraceOwners []string
	Client          *kube.Client
	Policy          *policy.Client
	Store           StateStore
	Logger          *slog.Logger
	Now             func() time.Time
	Interval        time.Duration
	// ReleaseAfterMisses is how many consecutive successful listings without a
	// pod are required before a previously observed workspace is released.
	ReleaseAfterMisses int
	// Namespace is this controller's own namespace, used for the state object.
	Namespace string
	// PilotOwners limits the controller to the listed Coder user ids. Empty
	// keeps the legacy "manage every desired user" behaviour for tests.
	PilotOwners []string
	// A second, explicit scope. It does not enable training, exchange or backup.
	ManagedStudents bool
	WorkspaceWeb    bool
	// SSDStorageClass is the admin-selected class rendered into new SSD
	// PV/PVC objects. Empty keeps the legacy empty-class static volume.
	SSDStorageClass string
	// StoragePolicy uses the storage service role for Home task claim/report.
	// It is nil unless the storage token is mounted; the runtime token is never
	// reused as a storage credential.
	StoragePolicy *policy.Client
	WorkerID      string
	// LonghornNamespace holds the standard Longhorn CRs created for Home backup.
	LonghornNamespace string
	// HomeInitImage is the operator-provided minimal image used for the
	// controlled Home initialization Pod (registered UID/GID, no privilege).
	HomeInitImage          string
	WorkspacePublicGateway string
	// ExchangeDAVImage is the trusted DAV image used by the never-created
	// scan to prove a resident DAV chain. Empty disables this exclusion.
	ExchangeDAVImage string
	// ExchangeOffboard is an explicit single-account opt-in executor. Nil keeps
	// the default-off legacy controller behaviour.
	ExchangeOffboard *offboard.Executor
	namespaceReports map[string]namespaceReceipt
	lastInventory    *inventoryStamp
	pendingHomeTask  *policy.HomeTask
	pendingBackup    *policy.HomeBackupTask

	mu                 sync.Mutex
	stats              Stats
	projections        projectionProofs
	failedVersionLists []string
}

// Stats is a snapshot of counters.
type Stats struct {
	Reconciles int64 `json:"reconciles"`
	// Applied includes confirmed objects to preserve the Policy status contract.
	Applied                int64 `json:"applied"`
	ProjectionWrites       int64 `json:"projection_writes"`
	ProjectionUnchanged    int64 `json:"projection_unchanged"`
	VersionListFailures    int64 `json:"version_list_failures"`
	StaleSkipped           int64 `json:"stale_skipped"`
	Users                  int   `json:"users"`
	Observations           int64 `json:"observations"`
	Releases               int64 `json:"releases"`
	UnconfirmedReleases    int64 `json:"unconfirmed_releases"`
	NeverCreatedCandidates int64 `json:"never_created_candidates"`
	NeverCreatedReleases   int64 `json:"never_created_releases"`
	ListFailures           int64 `json:"list_failures"`
	FullInventories        int64 `json:"full_inventories"`
	PodHeartbeats          int64 `json:"pod_heartbeats"`
	SkippedPods            int64 `json:"skipped_pods"`
	Errors                 int64 `json:"errors"`
	LastRevision           int64 `json:"last_revision"`
}

// manages reports whether this controller may project the account.
func (c *Controller) manages(userID string) bool {
	if len(c.PilotOwners) == 0 {
		return true
	}
	for _, owner := range c.PilotOwners {
		if owner == userID {
			return true
		}
	}
	return false
}

func (c *Controller) managesUser(u policy.User) bool {
	return c.manages(u.UserID) || (c.ManagedStudents && u.ManagedStudent)
}

func (c *Controller) Stats() Stats {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.stats
}

// Run reconciles once and then on an interval until ctx is cancelled.
func (c *Controller) Run(ctx context.Context) error {
	// A reacquired lease starts with a full report, even in the same process.
	c.namespaceReports = nil
	c.lastInventory = nil
	if c.Interval <= 0 {
		c.Interval = 30 * time.Second
	}
	ticker := time.NewTicker(c.Interval)
	defer ticker.Stop()
	for {
		if _, err := c.Reconcile(ctx); err != nil && !errors.Is(err, context.Canceled) {
			c.logger().Error("reconcile failed", "error", err)
			c.mu.Lock()
			c.stats.Errors++
			c.mu.Unlock()
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

// Reconcile performs one pass.
func (c *Controller) Reconcile(ctx context.Context) ([]policy.NamespaceStatus, error) {
	if c.Policy == nil || c.Client == nil {
		return nil, errors.New("controller is not configured")
	}
	state, err := c.Policy.DesiredState(ctx, 0)
	if err != nil {
		return nil, fmt.Errorf("fetch desired state: %w", err)
	}

	prev, err := c.loadState(ctx)
	if err != nil {
		return nil, fmt.Errorf("load controller state: %w", err)
	}
	if state.Revision < prev.Revision {
		c.mu.Lock()
		c.stats.StaleSkipped++
		c.mu.Unlock()
		c.logger().Warn("refusing an older snapshot",
			"snapshot_revision", state.Revision, "applied_revision", prev.Revision)
		return nil, nil
	}

	c.mu.Lock()
	projections := newProjectionPass(c.Client, c.projections)
	c.mu.Unlock()
	projections.readStableNamespaces(ctx, state.Users)
	statuses := make([]policy.NamespaceStatus, 0, len(state.Users))
	var errs []error
	managed := 0
	schedules := make([]policy.User, 0, len(state.Users))
	for _, user := range state.Users {
		if !c.managesUser(user) {
			continue
		}
		managed++
		status, err := c.reconcileUser(ctx, state, user, projections)
		if err != nil {
			status.Message = err.Error()
			errs = append(errs, fmt.Errorf("user %s: %w", user.UserID, err))
		} else if status.Applied > 0 {
			// An optional backup setting cannot invalidate a healthy namespace.
			// Skip stale projections and still surface failures to the operator.
			schedules = append(schedules, user)
		}
		statuses = append(statuses, status)
	}

	errs = append(errs, c.syncHomeSchedules(ctx, schedules, projections)...)
	c.recordProjections(projections)
	if err := c.reportNamespaces(ctx, state.Users, statuses); err != nil {
		errs = append(errs, err)
	}

	next := prev.clone()
	next.Revision = state.Revision
	if err := c.observe(ctx, state, &next); err != nil {
		errs = append(errs, err)
	}
	if c.Store != nil && !reflect.DeepEqual(prev, next) {
		if err := c.Store.Save(ctx, next); err != nil {
			errs = append(errs, fmt.Errorf("save controller state: %w", err))
		}
	}

	c.mu.Lock()
	c.stats.Reconciles++
	c.stats.Users = managed
	c.stats.LastRevision = state.Revision
	c.mu.Unlock()
	if err := c.processHomeTask(ctx, state); err != nil {
		errs = append(errs, err)
	}
	if err := c.processHomeBackupTask(ctx, state); err != nil {
		errs = append(errs, err)
	}
	if c.ExchangeOffboard != nil {
		if _, err := c.ExchangeOffboard.Reconcile(ctx); err != nil && !errors.Is(err, offboard.ErrDisabled) {
			errs = append(errs, fmt.Errorf("exchange offboard: %w", err))
		}
	}
	return statuses, errors.Join(errs...)
}

func (c *Controller) reconcileUser(ctx context.Context, state policy.DesiredState, user policy.User, projections *projectionPass) (policy.NamespaceStatus, error) {
	status := policy.NamespaceStatus{
		UserID:    user.UserID,
		Namespace: user.Namespace,
		Tier:      user.Tier,
		Suspended: user.Status == "suspended",
		Revision:  user.Revision,
	}
	namespace := projections.stableNamespaces[user.Namespace]
	if namespace == nil {
		stale, live, err := c.staleRevision(ctx, user.Namespace, user.Revision)
		if err != nil {
			return status, err
		}
		if stale {
			status.Ready = true
			c.mu.Lock()
			c.stats.StaleSkipped++
			c.mu.Unlock()
			return status, nil
		}
		namespace = live
	}
	projected := desiredUser(user)
	projected.Quota.Training = slices.Contains(c.TrainingOwners, user.UserID) || (c.ManagedStudents && c.managesUser(user) && user.ManagedTraining)
	projected.Quota.HomeGrace = slices.Contains(c.HomeGraceOwners, user.UserID) && homegrace.Eligible(user)
	if projected.Exchange != nil && projected.Exchange.Phase == "ready" {
		if err := c.verifyExchange(ctx, user); err != nil {
			status.Message = err.Error()
			return status, err
		}
	}
	exchangeBlocked := false
	if projected.Exchange != nil && projected.Exchange.Phase == "revoked" {
		state, err := c.exchangeMountState(ctx, user)
		if err != nil {
			state = "verification-blocked"
			status.Message = "exchange revoked: old mount state could not be verified"
		} else if state == "old-mount-present" {
			status.Message = "exchange revoked: existing workspace mount must be stopped or rebuilt"
		}
		projected.ExchangeMountState = state
		if state != "old-mount-absent" {
			exchangeBlocked = true
		}
	}
	ds := &desired.State{
		Version:     1,
		GeneratedAt: c.now(),
		Provisioner: desired.Provisioner{
			Namespace:      state.Provisioner.Namespace,
			ServiceAccount: state.Provisioner.ServiceAccount,
			ClusterRole:    "lab-runtime-provisioner",
		},
		Coder:                  desired.Coder{Namespace: state.Coder.Namespace, ServicePort: state.Coder.ServicePort},
		SSDStorageClass:        c.SSDStorageClass,
		WorkspacePublicGateway: c.WorkspacePublicGateway,
	}
	skipPV, skipPVC, err := c.verifyExistingSSD(ctx, user, projected.SSD, c.SSDStorageClass)
	if err != nil {
		return status, err
	}
	objects := project.UserObjects(ds, projected)
	objects = append(objects, project.PublicWeb(projected, c.WorkspaceWeb))
	proofs := make(projectionProofs, len(objects)+1)
	for _, obj := range objects {
		if obj.Resource == project.NamespaceResource {
			preserveProjectionTime(namespace, obj.Body, ds.GeneratedAt)
		}
		if skipPV && obj.Resource.Plural == "persistentvolumes" {
			continue
		}
		if skipPVC && obj.Resource.Plural == "persistentvolumeclaims" {
			continue
		}
		if err := projections.apply(ctx, proofs, namespace, obj); err != nil {
			return status, fmt.Errorf("apply %s/%s: %w", obj.Resource.Plural, obj.Name, err)
		}
		status.Applied++
	}
	tokenPolicy := project.Object{
		Resource: project.ServiceAccountRes, Namespace: user.Namespace, Name: "default",
		Body: map[string]any{"automountServiceAccountToken": false},
	}
	if err := projections.apply(ctx, proofs, namespace, tokenPolicy); err != nil {
		return status, fmt.Errorf("disable default service account token: %w", err)
	}
	if err := c.reportSSDBinding(ctx, user, projected.SSD); err != nil {
		return status, err
	}
	projections.confirm(proofs)
	status.Ready = !exchangeBlocked
	c.mu.Lock()
	c.stats.Applied += int64(status.Applied)
	c.mu.Unlock()
	return status, nil
}

// staleRevision refuses a per-user snapshot older than what the namespace
// already records. Reuse this same read to avoid clock-only writes.
func (c *Controller) staleRevision(ctx context.Context, namespace string, revision int64) (bool, map[string]any, error) {
	obj, found, err := c.Client.GetObject(ctx, project.NamespaceResource, "", namespace)
	if err != nil {
		return false, nil, fmt.Errorf("read namespace: %w", err)
	}
	if !found {
		return false, nil, nil
	}
	raw, _ := nestedMap(nestedMap(obj, "metadata"), "annotations")[project.RevisionAnno].(string)
	if raw == "" {
		return false, obj, nil
	}
	current, err := strconv.ParseInt(raw, 10, 64)
	if err != nil {
		return false, nil, fmt.Errorf("namespace %s has an unreadable revision %q", namespace, raw)
	}
	return revision < current, obj, nil
}
func (c *Controller) now() time.Time {
	if c.Now != nil {
		return c.Now().UTC()
	}
	return time.Now().UTC()
}

func (c *Controller) logger() *slog.Logger {
	if c.Logger != nil {
		return c.Logger
	}
	return slog.Default()
}

// Ready reports whether a first reconcile could run.
func (c *Controller) Ready(ctx context.Context) error {
	if c.Client == nil || c.Policy == nil {
		return errors.New("controller is not configured")
	}
	if _, err := c.Client.ServerVersion(ctx); err != nil {
		return fmt.Errorf("kubernetes api: %w", err)
	}
	if err := c.Policy.Ready(ctx); err != nil {
		return fmt.Errorf("policy service: %w", err)
	}
	return nil
}
