// Package controller projects W2's bulk desired state into Kubernetes, reports
// NamespaceReady, and feeds real object observations back to the policy service.
//
// The write path is single-writer: main() wraps Run in a lease elector, and the
// per-namespace revision annotation is a second guard against an older snapshot
// being applied after a newer one.
package controller

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/id"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/offboard"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
	"lab.example.org/lab-runtime/internal/training"
)

// StateStore persists the last applied revision and the UIDs already observed,
// so a restarted controller does not release a workspace it simply forgot.
type StateStore interface {
	Load(ctx context.Context) (State, error)
	Save(ctx context.Context, state State) error
}

// State is the durable controller memory.
type State struct {
	Revision int64               `json:"revision"`
	Observed map[string]Observed `json:"observed"`
}

// Observed is the last evidence for one workspace instance. The identity is
// kept so a later "missing" observation can name the exact object that went
// away instead of sending an empty one.
type ObservedObject struct {
	UID           string    `json:"uid,omitempty"`
	Name          string    `json:"name,omitempty"`
	BuildID       string    `json:"build_id,omitempty"`
	ReservationID string    `json:"reservation_id,omitempty"`
	SpecRevision  int64     `json:"spec_revision,omitempty"`
	LastSeen      time.Time `json:"last_seen,omitempty"`
	Misses        int       `json:"misses,omitempty"`
}

type Observed struct {
	UID           string    `json:"uid,omitempty"`
	Name          string    `json:"name,omitempty"`
	BuildID       string    `json:"build_id,omitempty"`
	ReservationID string    `json:"reservation_id,omitempty"`
	SpecRevision  int64     `json:"spec_revision,omitempty"`
	LastSeen      time.Time `json:"last_seen,omitempty"`
	Misses        int       `json:"misses,omitempty"`
	// Failed marks terminal failed Pods: Policy expiry, not a direct release.
	Failed bool `json:"failed,omitempty"`
	// NeverCreated counts consecutive complete scans in which no pod, controller
	// or job existed for this workspace instance.
	NeverCreated         int  `json:"never_created,omitempty"`
	NeverCreatedReleased bool `json:"never_created_released,omitempty"`
	// Objects retains every pod UID seen for this workspace generation. A
	// rollout can briefly have more than one Pod for one reservation; each
	// disappeared UID must be reported missing or the old active observation
	// keeps the reservation held forever.
	Objects map[string]ObservedObject `json:"objects,omitempty"`
}

// ConfigMapStore keeps the state in a ConfigMap in the controller's namespace.
type ConfigMapStore struct {
	Client    *kube.Client
	Namespace string
	Name      string
}

var ConfigMapResource = kube.Core("configmaps")

func (s ConfigMapStore) Load(ctx context.Context) (State, error) {
	obj, found, err := s.Client.GetObject(ctx, ConfigMapResource, s.Namespace, s.Name)
	if err != nil {
		return State{}, err
	}
	if !found {
		return State{Observed: map[string]Observed{}}, nil
	}
	raw := ""
	if data, ok := obj["data"].(map[string]any); ok {
		raw, _ = data["state.json"].(string)
	}
	if raw == "" {
		return State{Observed: map[string]Observed{}}, nil
	}
	state := State{}
	if err := json.Unmarshal([]byte(raw), &state); err != nil {
		return State{}, fmt.Errorf("decode controller state: %w", err)
	}
	if state.Observed == nil {
		state.Observed = map[string]Observed{}
	}
	return state, nil
}

func (s ConfigMapStore) Save(ctx context.Context, state State) error {
	if state.Observed == nil {
		state.Observed = map[string]Observed{}
	}
	raw, err := json.Marshal(state)
	if err != nil {
		return err
	}
	obj := map[string]any{
		"apiVersion": "v1",
		"kind":       "ConfigMap",
		"metadata": map[string]any{
			"name":      s.Name,
			"namespace": s.Namespace,
			"labels":    map[string]any{"app.kubernetes.io/name": "lab-runtime"},
		},
		"data": map[string]any{"state.json": string(raw)},
	}
	_, err = s.Client.ApplyObject(ctx, project.FieldManager, ConfigMapResource, s.Namespace, s.Name, obj)
	return err
}

// MemoryStore is used by tests and single-shot runs.
type MemoryStore struct {
	mu    sync.Mutex
	state State
}

func (m *MemoryStore) Load(context.Context) (State, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.state.Observed == nil {
		m.state.Observed = map[string]Observed{}
	}
	return m.state, nil
}

func (m *MemoryStore) Save(_ context.Context, state State) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.state = state
	return nil
}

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
	pendingHomeTask  *policy.HomeTask
	pendingBackup    *policy.HomeBackupTask

	mu       sync.Mutex
	stats    Stats
	applied  int64
	observed map[string]Observed
}

// Stats is a snapshot of counters.
type Stats struct {
	Reconciles             int64 `json:"reconciles"`
	Applied                int64 `json:"applied"`
	StaleSkipped           int64 `json:"stale_skipped"`
	Users                  int   `json:"users"`
	Observations           int64 `json:"observations"`
	Releases               int64 `json:"releases"`
	UnconfirmedReleases    int64 `json:"unconfirmed_releases"`
	NeverCreatedCandidates int64 `json:"never_created_candidates"`
	NeverCreatedReleases   int64 `json:"never_created_releases"`
	ListFailures           int64 `json:"list_failures"`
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

func (c *Controller) Stats() Stats {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.stats
}

// Run reconciles once and then on an interval until ctx is cancelled.
func (c *Controller) Run(ctx context.Context) error {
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
	if err := state.Validate(); err != nil {
		return nil, fmt.Errorf("invalid desired state: %w", err)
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

	statuses := make([]policy.NamespaceStatus, 0, len(state.Users))
	var errs []error
	managed := 0
	for _, user := range state.Users {
		if !c.manages(user.UserID) {
			continue
		}
		managed++
		status, err := c.reconcileUser(ctx, state, user)
		if err != nil {
			status.Message = err.Error()
			errs = append(errs, fmt.Errorf("user %s: %w", user.UserID, err))
		}
		statuses = append(statuses, status)
	}

	if len(statuses) > 0 {
		ack, err := c.Policy.ReportNamespaces(ctx, statuses)
		if err != nil {
			errs = append(errs, fmt.Errorf("report namespace status: %w", err))
		} else if ack.Rejected > 0 {
			c.logger().Warn("policy rejected namespace status rows", "rejected", ack.Rejected)
		}
	}

	next := State{Revision: state.Revision, Observed: prev.Observed}
	if err := c.observe(ctx, state, &next); err != nil {
		errs = append(errs, err)
	}
	if err := c.Store.Save(ctx, next); err != nil {
		errs = append(errs, fmt.Errorf("save controller state: %w", err))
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

func (c *Controller) reconcileUser(ctx context.Context, state policy.DesiredState, user policy.User) (policy.NamespaceStatus, error) {
	status := policy.NamespaceStatus{
		UserID:    user.UserID,
		Namespace: user.Namespace,
		Tier:      user.Tier,
		Suspended: user.Status == "suspended",
		Revision:  user.Revision,
	}
	stale, current, err := c.staleRevision(ctx, user.Namespace, user.Revision)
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
	_ = current

	projected := desiredUser(user)
	projected.Quota.Training = slices.Contains(c.TrainingOwners, user.UserID)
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
	for _, obj := range project.UserObjects(ds, projected) {
		if skipPV && obj.Resource.Plural == "persistentvolumes" {
			continue
		}
		if skipPVC && obj.Resource.Plural == "persistentvolumeclaims" {
			continue
		}
		if _, err := c.Client.ApplyObject(ctx, project.FieldManager, obj.Resource, obj.Namespace, obj.Name, obj.Body); err != nil {
			return status, fmt.Errorf("apply %s/%s: %w", obj.Resource.Plural, obj.Name, err)
		}
		status.Applied++
	}
	if err := c.syncHomeRecurringJob(ctx, user); err != nil {
		return status, err
	}
	if _, err := c.Client.PatchObject(ctx, project.ServiceAccountRes, user.Namespace, "default", map[string]any{
		"automountServiceAccountToken": false,
	}); err != nil {
		return status, fmt.Errorf("disable default service account token: %w", err)
	}
	if err := c.reportSSDBinding(ctx, user, projected.SSD); err != nil {
		return status, err
	}
	status.Ready = !exchangeBlocked
	c.mu.Lock()
	c.stats.Applied += int64(status.Applied)
	c.mu.Unlock()
	return status, nil
}

// staleRevision refuses a per-user snapshot older than what the namespace
// already records.
func (c *Controller) staleRevision(ctx context.Context, namespace string, revision int64) (bool, int64, error) {
	obj, found, err := c.Client.GetObject(ctx, project.NamespaceResource, "", namespace)
	if err != nil {
		return false, 0, fmt.Errorf("read namespace: %w", err)
	}
	if !found {
		return false, 0, nil
	}
	raw, _ := nestedMap(nestedMap(obj, "metadata"), "annotations")[project.RevisionAnno].(string)
	if raw == "" {
		return false, 0, nil
	}
	current, err := strconv.ParseInt(raw, 10, 64)
	if err != nil {
		return false, 0, fmt.Errorf("namespace %s has an unreadable revision %q", namespace, raw)
	}
	return revision < current, current, nil
}

// isCompletedHomeInitPod recognizes the controller's own completed, identity-
// checked Home initialization Pod. It must not keep a never-created reservation
// alive forever, but an unknown Pod still must. The image and all identity/PVC
// labels are verified; a bare home-init label is not enough.
func (c *Controller) isCompletedHomeInitPod(ctx context.Context, pod map[string]any, user policy.User) bool {
	if c.HomeInitImage == "" {
		return false
	}
	meta := nestedMap(pod, "metadata")
	labels := nestedMap(meta, "labels")
	if labels["lab.example/home-init"] != "true" || labels["lab.example/owner-id"] != user.UserID ||
		labels["lab.example/home-claim"] != policy.HomeClaimFor(user.UserID) {
		return false
	}
	for _, key := range []string{"lab.example/pvc-uid", "lab.example/home-task-id", "lab.example/home-attempt", "lab.example/home-uid", "lab.example/home-gid"} {
		if value, _ := labels[key].(string); value == "" {
			return false
		}
	}
	attempt, err := strconv.Atoi(stringValue(labels["lab.example/home-attempt"]))
	if err != nil || attempt < 1 {
		return false
	}
	uid, _ := labels["lab.example/home-uid"].(string)
	gid, _ := labels["lab.example/home-gid"].(string)
	if user.Home.UID != nil && uid != strconv.FormatInt(*user.Home.UID, 10) {
		return false
	}
	if user.Home.GID != nil && gid != strconv.FormatInt(*user.Home.GID, 10) {
		return false
	}
	pvc, found, err := c.Client.GetObject(ctx, project.PVClaimResource, user.Namespace, user.Home.Claim)
	if err != nil || !found {
		return false
	}
	if stringValue(nestedMap(pvc, "metadata")["uid"]) != stringValue(labels["lab.example/pvc-uid"]) {
		return false
	}
	volumes, _ := nestedMap(pod, "spec")["volumes"].([]any)
	containers, _ := nestedMap(pod, "spec")["containers"].([]any)
	homeVolume := ""
	for _, raw := range volumes {
		v, _ := raw.(map[string]any)
		ref, _ := v["persistentVolumeClaim"].(map[string]any)
		if stringValue(ref["claimName"]) == user.Home.Claim {
			homeVolume = stringValue(v["name"])
		}
	}
	if homeVolume == "" || len(containers) != 1 {
		return false
	}
	container, _ := containers[0].(map[string]any)
	hasMount := false
	mounts, _ := container["volumeMounts"].([]any)
	for _, raw := range mounts {
		m, _ := raw.(map[string]any)
		if stringValue(m["mountPath"]) == "/home" && stringValue(m["name"]) == homeVolume {
			hasMount = true
		}
	}
	if !hasMount {
		return false
	}
	if status := stringValue(nestedMap(pod, "status")["phase"]); status != "Succeeded" {
		return false
	}
	containers, _ = nestedMap(pod, "spec")["containers"].([]any)
	if len(containers) == 0 {
		return false
	}
	for _, raw := range containers {
		container, _ := raw.(map[string]any)
		if stringValue(container["image"]) != c.HomeInitImage {
			return false
		}
	}
	statusContainers, _ := nestedMap(pod, "status")["containerStatuses"].([]any)
	if len(statusContainers) == 0 {
		return false
	}
	for _, raw := range statusContainers {
		cs, _ := raw.(map[string]any)
		state, _ := cs["state"].(map[string]any)
		terminated, _ := state["terminated"].(map[string]any)
		if terminated == nil || terminated["exitCode"] != float64(0) {
			return false
		}
	}
	return true
}

// observe lists real objects and reports them. A failed LIST is never treated
// as "the object disappeared".
func (c *Controller) observe(ctx context.Context, state policy.DesiredState, next *State) error {
	namespaces := map[string]policy.User{}
	ownerOf := map[string]policy.User{}
	for _, user := range state.Users {
		if !c.manages(user.UserID) {
			continue
		}
		namespaces[user.Namespace] = user
		for _, ws := range user.Workspaces {
			ownerOf[ws.ID] = user
		}
	}
	now := c.now()
	scanID := id.New()
	// Upgrade recovery: old state may know only the latest Pod UID. Read the
	// authoritative active identities for the exact reservation generation and
	// merge them before deciding what is missing. A failed/mismatched read does
	// not grant release; it keeps the reservation held for retry.
	recoveryBlocked := map[string]bool{}
	for _, user := range state.Users {
		if !c.manages(user.UserID) {
			continue
		}
		for _, ws := range user.Workspaces {
			prev := next.Observed[ws.ID]
			if prev.UID == "" && len(prev.Objects) == 0 {
				continue
			}
			if ws.BuildID == "" || ws.ReservationID == "" || ws.SpecRevision < 1 {
				recoveryBlocked[ws.ID] = true
				continue
			}
			active, err := c.Policy.ActivePods(ctx, policy.ActivePodsRequest{
				WorkspaceID: ws.ID, OwnerID: user.UserID, Namespace: user.Namespace,
				BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision})
			if err != nil || active.WorkspaceID != ws.ID || active.BuildID != ws.BuildID ||
				active.ReservationID != ws.ReservationID || active.SpecRevision != ws.SpecRevision ||
				active.Namespace != user.Namespace {
				recoveryBlocked[ws.ID] = true
				continue
			}
			if prev.Objects == nil {
				prev.Objects = map[string]ObservedObject{}
			}
			for _, pod := range active.Pods {
				if pod.Name == "" || pod.UID == "" {
					recoveryBlocked[ws.ID] = true
					break
				}
				prev.Objects[pod.UID] = ObservedObject{UID: pod.UID, Name: pod.Name,
					BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision,
					LastSeen: now}
			}
			next.Observed[ws.ID] = prev
		}
	}
	pods, err := c.Client.ListObjects(ctx, project.PodResource, "", "")
	if err != nil {
		// A failed listing is "unknown", never "disappeared": report nothing
		// and keep every previous UID so nothing is released.
		c.mu.Lock()
		c.stats.ListFailures++
		c.mu.Unlock()
		return fmt.Errorf("list pods: %w", err)
	}

	// The never-created evidence needs every object kind that can create a Pod.
	// A failed list aborts the scan: an incomplete union is never evidence.
	controllerKinds := []struct {
		resource kube.Resource
		label    string
	}{
		{project.DeploymentResource, "deployments"},
		{project.ReplicaSetResource, "replicasets"},
		{project.StatefulSetResource, "statefulsets"},
		{project.DaemonSetResource, "daemonsets"},
	}
	jobKinds := []struct {
		resource kube.Resource
		label    string
	}{
		{project.JobResource, "jobs"},
		{project.CronJobResource, "cronjobs"},
	}
	unattributedByNS := map[string]int{}
	managedNS := map[string]bool{}
	for _, user := range state.Users {
		if c.manages(user.UserID) {
			managedNS[user.Namespace] = true
		}
	}
	type unattributedObject struct {
		kind      string
		namespace string
		object    map[string]any
	}
	var unattributed []unattributedObject
	var managedDeployments, managedReplicasets []map[string]any
	controllersByWS := map[string][]string{}
	for _, kind := range controllerKinds {
		objects, err := c.Client.ListObjects(ctx, kind.resource, "", "")
		if err != nil {
			c.mu.Lock()
			c.stats.ListFailures++
			c.mu.Unlock()
			return fmt.Errorf("list %s: %w", kind.label, err)
		}
		for _, object := range objects {
			meta := nestedMap(object, "metadata")
			name, _ := meta["name"].(string)
			namespace, _ := meta["namespace"].(string)
			if !managedNS[namespace] {
				continue
			}
			if kind.label == "deployments" {
				managedDeployments = append(managedDeployments, object)
			}
			if kind.label == "replicasets" {
				managedReplicasets = append(managedReplicasets, object)
			}
			wsID := objectWorkspaceID(object)
			if wsID == "" {
				unattributed = append(unattributed, unattributedObject{kind: kind.label, namespace: namespace, object: object})
				continue
			}
			controllersByWS[wsID] = append(controllersByWS[wsID], kind.label+"/"+name)
		}
	}
	jobsByWS := map[string][]string{}
	for _, kind := range jobKinds {
		objects, err := c.Client.ListObjects(ctx, kind.resource, "", "")
		if err != nil {
			c.mu.Lock()
			c.stats.ListFailures++
			c.mu.Unlock()
			return fmt.Errorf("list %s: %w", kind.label, err)
		}
		for _, object := range objects {
			meta := nestedMap(object, "metadata")
			name, _ := meta["name"].(string)
			namespace, _ := meta["namespace"].(string)
			if !managedNS[namespace] {
				continue
			}
			wsID := objectWorkspaceID(object)
			if wsID == "" {
				unattributed = append(unattributed, unattributedObject{kind: kind.label, namespace: namespace, object: object})
				continue
			}
			jobsByWS[wsID] = append(jobsByWS[wsID], kind.label+"/"+name)
		}
	}
	podsByWS := map[string][]string{}
	gracePods := map[string][]map[string]any{}
	for _, pod := range pods {
		meta := nestedMap(pod, "metadata")
		labels := nestedMap(meta, "labels")
		wsID, _ := labels[project.WorkspaceIDLabel].(string)
		name, _ := meta["name"].(string)
		ns, _ := meta["namespace"].(string)
		if u, ok := namespaces[ns]; ok && (name == homegrace.Name || slices.Contains(c.HomeGraceOwners, u.UserID)) {
			gracePods[ns] = append(gracePods[ns], pod)
			if name == homegrace.Name {
				// Ignore only the complete, non-mounting management shape.
				// Keep corrupt or unrelated objects in the normal release checks.
				if b, valid := homegrace.Match(pod, u.UserID, true); valid && u.Home.Volume == "pvc-"+b.PVCUID {
					continue
				}
			}
		}
		if wsID != "" {
			podsByWS[wsID] = append(podsByWS[wsID], name)
		} else if namespace, _ := meta["namespace"].(string); managedNS[namespace] {
			user, managed := namespaces[namespace]
			if managed && c.isCompletedHomeInitPod(ctx, pod, user) {
				continue
			}
			unattributed = append(unattributed, unattributedObject{kind: "pods", namespace: namespace, object: pod})
		}
	}
	trustedDAV := c.trustedDAVObjects(namespaces, managedDeployments, managedReplicasets, pods)
	// Only discount independently attested training objects. Incomplete
	// observations continue to hold workspace releases.
	plans := map[string]policy.TrainingPlan{}
	trustedJobs := map[string]bool{}
	for _, item := range unattributed {
		if item.kind != "jobs" || c.Policy == nil {
			continue
		}
		owner := namespaces[item.namespace].UserID
		id := training.ID(item.object)
		if !slices.Contains(c.TrainingOwners, owner) || !training.ValidID(id) {
			continue
		}
		plan, err := c.Policy.TrainingPlan(ctx, id)
		if err != nil || plan.ID != id || plan.Owner != owner || plan.JobUID == "" || training.MatchJob(plan, training.FromList(item.object, "jobs")) != nil {
			continue
		}
		plans[id] = plan
		trustedJobs[davObjectKey("jobs", item.namespace, item.object)] = true
	}
	for _, item := range unattributed {
		if trustedJobs[davObjectKey(item.kind, item.namespace, item.object)] {
			continue
		}
		if item.kind == "pods" {
			if p, ok := plans[training.ID(item.object)]; ok && p.PodUID != "" && training.MatchPod(p, training.FromList(item.object, "pods"), true) == nil {
				continue
			}
		}
		if trustedDAV[davObjectKey(item.kind, item.namespace, item.object)] {
			continue
		}
		unattributedByNS[item.namespace]++
	}
	for namespace, count := range unattributedByNS {
		if count > 0 {
			// One bounded line per managed namespace and scan: no object names,
			// no environment values, no user paths.
			c.logger().Info("unattributable objects keep the namespace non-empty",
				"namespace", namespace, "objects", count)
		}
	}

	live := map[string]bool{}
	livePods := map[string]bool{}
	blockedWS := map[string]bool{}
	terminal := make([]policy.Observation, 0, 2)
	observations := make([]policy.Observation, 0, len(pods))
	skipped := 0
	for _, pod := range pods {
		meta := nestedMap(pod, "metadata")
		namespace, _ := meta["namespace"].(string)
		user, managed := namespaces[namespace]
		if !managed {
			continue
		}
		labels := nestedMap(meta, "labels")
		workspaceID, _ := labels[project.WorkspaceIDLabel].(string)
		if workspaceID == "" {
			continue
		}
		identity, ok := identityFromLabels(labels)
		if !ok {
			// A workspace pod without the trusted build identity cannot be
			// evidence for any reservation.
			skipped++
			blockedWS[workspaceID] = true
			continue
		}
		uid, _ := meta["uid"].(string)
		podName, _ := meta["name"].(string)
		if uid == "" || podName == "" {
			skipped++
			blockedWS[workspaceID] = true
			continue
		}
		stateName := podState(pod)
		observation := policy.Observation{
			WorkspaceID: workspaceID, CoderUserID: user.UserID, Namespace: namespace,
			BuildID: identity.BuildID, ReservationID: identity.ReservationID, SpecRevision: identity.SpecRevision,
			Kind: "pod", Name: podName, UID: uid, State: stateName,
			CPU: podCPU(pod), Memory: podMemory(pod), GPUStandard: podGPU(pod),
			ObservedAt: now, Source: "kubernetes", ScanID: scanID, ListComplete: true,
		}
		if stateName == "failed" {
			// A failed Pod is terminal evidence only after the whole workspace is
			// proven clear. Keep its identity in state meanwhile.
			terminal = append(terminal, observation)
			prev := next.Observed[workspaceID]
			if prev.UID != "" && (prev.BuildID != identity.BuildID || prev.ReservationID != identity.ReservationID || prev.SpecRevision != identity.SpecRevision) {
				prev = Observed{}
			}
			if prev.Objects == nil {
				prev.Objects = map[string]ObservedObject{}
			}
			prev.Objects[uid] = ObservedObject{UID: uid, Name: podName, BuildID: identity.BuildID,
				ReservationID: identity.ReservationID, SpecRevision: identity.SpecRevision, LastSeen: now}
			prev.UID, prev.Name = uid, podName
			prev.BuildID, prev.ReservationID, prev.SpecRevision = identity.BuildID, identity.ReservationID, identity.SpecRevision
			prev.LastSeen = now
			prev.Failed = true
			next.Observed[workspaceID] = prev
			continue
		}
		if stateName == "succeeded" {
			observations = append(observations, observation)
			continue
		}
		observations = append(observations, observation)
		live[workspaceID] = true
		livePods[uid] = true
		prev := next.Observed[workspaceID]
		if prev.UID != "" && (prev.BuildID != identity.BuildID || prev.ReservationID != identity.ReservationID || prev.SpecRevision != identity.SpecRevision) {
			prev = Observed{}
		}
		if prev.Objects == nil {
			prev.Objects = map[string]ObservedObject{}
		}
		// A persisted legacy state has only the primary UID. Preserve it as a
		// known object when a replacement Pod appears, otherwise its active
		// observation can never be retired.
		if prev.UID != "" && prev.UID != uid {
			if _, exists := prev.Objects[prev.UID]; !exists {
				prev.Objects[prev.UID] = ObservedObject{UID: prev.UID, Name: prev.Name,
					BuildID: prev.BuildID, ReservationID: prev.ReservationID,
					SpecRevision: prev.SpecRevision, LastSeen: prev.LastSeen}
			}
		}
		prev.Objects[uid] = ObservedObject{UID: uid, Name: podName, BuildID: identity.BuildID,
			ReservationID: identity.ReservationID, SpecRevision: identity.SpecRevision, LastSeen: now}
		prev.UID, prev.Name = uid, podName
		prev.BuildID, prev.ReservationID, prev.SpecRevision = identity.BuildID, identity.ReservationID, identity.SpecRevision
		prev.LastSeen, prev.Misses = now, 0
		next.Observed[workspaceID] = prev
	}

	// Even when a new Pod is live, every previously observed UID that is no
	// longer in this complete scan must become an explicit missing observation.
	// Otherwise an old rollout Pod's active evidence blocks release forever.
	for wsID, prev := range next.Observed {
		if !live[wsID] {
			continue
		}
		for uid, object := range prev.Objects {
			if uid == prev.UID || livePods[uid] {
				continue
			}
			object.Misses++
			prev.Objects[uid] = object
			terminal = append(terminal, policy.Observation{
				WorkspaceID: wsID, CoderUserID: ownerOf[wsID].UserID, Namespace: ownerOf[wsID].Namespace,
				BuildID: object.BuildID, ReservationID: object.ReservationID, SpecRevision: object.SpecRevision,
				Kind: "pod", Name: object.Name, UID: object.UID, State: "missing",
				ObservedAt: now, Source: "kubernetes", ScanID: scanID, ListComplete: true,
			})
		}
		next.Observed[wsID] = prev
	}

	// Workspaces the backend knows about but which have no pod in this scan.
	for _, user := range state.Users {
		if !c.manages(user.UserID) {
			continue
		}
		for _, ws := range user.Workspaces {
			if live[ws.ID] {
				continue
			}
			prev := next.Observed[ws.ID]
			if prev.UID != "" && prev.Name != "" && !sameGeneration(prev, ws) {
				// A new trusted build/reservation/revision must not reuse the
				// previous object UID as current missing/release evidence. If an
				// old object is still listed, the fresh branch below keeps the
				// namespace non-empty and blocks release conservatively.
				prev = Observed{}
			}
			if prev.UID == "" || prev.Name == "" {
				if unattributedByNS[user.Namespace] > 0 {
					// An object in the managed namespace cannot be attributed to a
					// workspace, so the namespace is not proven empty.
					delete(next.Observed, ws.ID)
					continue
				}
				if len(podsByWS[ws.ID]) > 0 || len(controllersByWS[ws.ID]) > 0 || len(jobsByWS[ws.ID]) > 0 {
					// Any pod, controller or job still owns this workspace.
					delete(next.Observed, ws.ID)
					continue
				}
				// A new instance generation starts with fresh evidence, even
				// when the previous generation was already released.
				if !sameGeneration(prev, ws) {
					prev = Observed{}
				}
				if prev.NeverCreatedReleased {
					continue
				}
				prev.NeverCreated++
				prev.BuildID, prev.ReservationID, prev.SpecRevision = ws.BuildID, ws.ReservationID, ws.SpecRevision
				prev.LastSeen = now
				next.Observed[ws.ID] = prev
				threshold := c.ReleaseAfterMisses
				if threshold <= 0 {
					threshold = 2
				}
				if prev.NeverCreated < threshold || ws.BuildID == "" || ws.ReservationID == "" {
					continue
				}
				released, err := c.Policy.ReleaseNeverCreated(ctx, ws.ID, policy.NeverCreatedReleaseRequest{
					WorkspaceID: ws.ID, CoderUserID: user.UserID, Namespace: user.Namespace,
					BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision,
					ScanID: scanID, ListComplete: true, Pods: []string{}, Controllers: []string{},
					Jobs: []string{}, ObservedAt: now, Reason: "no_pod_or_controller_in_complete_scans",
				})
				if err != nil {
					// Keep the evidence and retry on a later scan.
					c.mu.Lock()
					c.stats.Errors++
					c.mu.Unlock()
					continue
				}
				if released {
					prev.NeverCreatedReleased = true
					next.Observed[ws.ID] = prev
					c.mu.Lock()
					c.stats.NeverCreatedReleases++
					c.mu.Unlock()
				}
				continue
			}
			if prev.Failed && len(podsByWS[ws.ID]) > 0 {
				// The failed Pod is still listed; its terminal observation was
				// produced by the live Pod pass. Do not duplicate it as missing.
				next.Observed[ws.ID] = prev
				continue
			}
			for uid, object := range prev.Objects {
				if uid == prev.UID {
					continue
				}
				object.Misses++
				prev.Objects[uid] = object
				terminal = append(terminal, policy.Observation{
					WorkspaceID: ws.ID, CoderUserID: user.UserID, Namespace: user.Namespace,
					BuildID: object.BuildID, ReservationID: object.ReservationID, SpecRevision: object.SpecRevision,
					Kind: "pod", Name: object.Name, UID: object.UID, State: "missing",
					ObservedAt: now, Source: "kubernetes", ScanID: scanID, ListComplete: true,
				})
			}
			prev.Misses++
			next.Observed[ws.ID] = prev
			terminal = append(terminal, policy.Observation{
				WorkspaceID: ws.ID, CoderUserID: user.UserID, Namespace: user.Namespace,
				BuildID: prev.BuildID, ReservationID: prev.ReservationID, SpecRevision: prev.SpecRevision,
				Kind: "pod", Name: prev.Name, UID: prev.UID, State: "missing",
				ObservedAt: now, Source: "kubernetes", ScanID: scanID, ListComplete: true,
			})
		}
	}

	// Terminal observations (missing/failed) can cause Policy
	// ExpireReservations to reclaim capacity. Submit them only after the full
	// scan proves this workspace has no live Pod, controller, Job, unattributable
	// object and the Policy identity recovery did not fail.
	ready := map[string]bool{}
	for _, user := range state.Users {
		if !c.manages(user.UserID) {
			continue
		}
		for _, ws := range user.Workspaces {
			ready[ws.ID] = !recoveryBlocked[ws.ID] && !blockedWS[ws.ID] && !live[ws.ID] &&
				len(controllersByWS[ws.ID]) == 0 && len(jobsByWS[ws.ID]) == 0 &&
				unattributedByNS[user.Namespace] == 0
		}
	}
	for _, observation := range terminal {
		if ready[observation.WorkspaceID] {
			observations = append(observations, observation)
		}
	}

	c.mu.Lock()
	c.stats.SkippedPods += int64(skipped)
	c.mu.Unlock()
	if len(observations) > 0 {
		const batch = 500
		for start := 0; start < len(observations); start += batch {
			end := start + batch
			if end > len(observations) {
				end = len(observations)
			}
			ack, err := c.Policy.ReportObservations(ctx, observations[start:end])
			if err != nil {
				return fmt.Errorf("report observations: %w", err)
			}
			if len(ack.Rejected) != 0 || ack.Accepted != end-start {
				return fmt.Errorf("policy accepted %d of %d observations%s; no release attempted",
					ack.Accepted, end-start, rejectionSummary(ack.Rejected))
			}
		}
		c.mu.Lock()
		c.stats.Observations += int64(len(observations))
		for _, seen := range next.Observed {
			if seen.UID == "" && seen.NeverCreated > 0 {
				c.stats.NeverCreatedCandidates++
			}
		}
		c.mu.Unlock()
	}

	// Release only one exact instance, and only after the server confirms.
	threshold := c.ReleaseAfterMisses
	if threshold <= 0 {
		threshold = 2
	}
	for wsID, seen := range next.Observed {
		if seen.Misses < threshold || seen.UID == "" || seen.Failed {
			continue
		}
		user, ok := ownerOf[wsID]
		if !ok {
			continue
		}
		// A vanished Pod is not enough while its controller/job or any
		// unattributable object in the namespace still holds the workload.
		// Those objects can recreate an instance or retain the reservation.
		if !ready[wsID] {
			continue
		}
		released, err := c.Policy.ReleaseWorkspace(ctx, policy.ReleasedRequest{
			WorkspaceID: wsID, CoderUserID: user.UserID, Namespace: user.Namespace,
			BuildID: seen.BuildID, ReservationID: seen.ReservationID, SpecRevision: seen.SpecRevision,
			ObjectUID: seen.UID, Reason: "stopped", ObservedAt: now, ScanID: scanID,
		})
		if err != nil {
			// Keep the evidence and retry on the next scan.
			return fmt.Errorf("release workspace %s: %w", wsID, err)
		}
		if !released {
			// The server did not confirm (another object still exists, or the
			// reservation is already gone). Keep the UID and retry.
			c.mu.Lock()
			c.stats.UnconfirmedReleases++
			c.mu.Unlock()
			continue
		}
		delete(next.Observed, wsID)
		c.mu.Lock()
		c.stats.Releases++
		c.mu.Unlock()
	}
	c.syncHomeGrace(ctx, namespaces, gracePods, plans)
	return nil
}

// sameGeneration reports whether cached evidence belongs to the exact trusted
// instance the desired state now names. A legacy cache without identity is not
// proof for a named generation; it must be replaced by fresh scans.
func sameGeneration(prev Observed, ws policy.WorkspaceProjection) bool {
	if ws.BuildID == "" || ws.ReservationID == "" {
		return true
	}
	if prev.BuildID == "" || prev.ReservationID == "" {
		return false
	}
	return prev.BuildID == ws.BuildID && prev.ReservationID == ws.ReservationID &&
		prev.SpecRevision == ws.SpecRevision
}

// rejectionSummary keeps the backend's bounded workspace id/reason so an
// accepted/rejected mismatch is diagnosable without dumping requests or tokens.
func rejectionSummary(rejected []struct {
	WorkspaceID string `json:"workspace_id"`
	Reason      string `json:"reason"`
}) string {
	if len(rejected) == 0 {
		return ""
	}
	const limit = 5
	parts := make([]string, 0, limit)
	for i, item := range rejected {
		if i == limit {
			break
		}
		id, reason := item.WorkspaceID, item.Reason
		if len(id) > 80 {
			id = id[:80]
		}
		if len(reason) > 120 {
			reason = reason[:120]
		}
		parts = append(parts, id+":"+reason)
	}
	return " (rejected " + strconv.Itoa(len(rejected)) + ": " + strings.Join(parts, "; ") + ")"
}

// objectWorkspaceID reads the trusted workspace label from a pod or from the
// controller's Pod template. The real template puts app/workspace at the top
// level and keeps lab.example/workspace-id in spec.template.metadata.labels.
func objectWorkspaceID(object map[string]any) string {
	spec := nestedMap(object, "spec")
	jobTemplate := nestedMap(nestedMap(nestedMap(spec, "jobTemplate"), "spec"), "template")
	paths := []map[string]any{
		nestedMap(nestedMap(object, "metadata"), "labels"),
		nestedMap(nestedMap(nestedMap(spec, "template"), "metadata"), "labels"),
		nestedMap(nestedMap(jobTemplate, "metadata"), "labels"),
	}
	found := ""
	for _, labels := range paths {
		id, _ := labels[project.WorkspaceIDLabel].(string)
		if id == "" {
			continue
		}
		if found != "" && found != id {
			// Conflicting trusted labels cannot be attributed; treat as unknown.
			return ""
		}
		found = id
	}
	return found
}

// identity is the trusted build identity carried on a managed pod.
type identity struct {
	BuildID       string
	ReservationID string
	SpecRevision  int64
}

// identityFromLabels reads and validates the protected labels. A pod that lacks
// them predates round four or was created outside the gate; it is not evidence.
func identityFromLabels(labels map[string]any) (identity, bool) {
	buildID, _ := labels["lab.example/build-id"].(string)
	reservationID, _ := labels["lab.example/reservation-id"].(string)
	revisionRaw, _ := labels["lab.example/spec-revision"].(string)
	if buildID == "" || reservationID == "" || revisionRaw == "" {
		return identity{}, false
	}
	revision, err := strconv.ParseInt(revisionRaw, 10, 64)
	if err != nil || revision < 1 {
		return identity{}, false
	}
	return identity{BuildID: buildID, ReservationID: reservationID, SpecRevision: revision}, true
}

func podState(pod map[string]any) string {
	meta := nestedMap(pod, "metadata")
	if meta["deletionTimestamp"] != nil {
		return "running" // terminating pods still hold capacity
	}
	phase, _ := nestedMap(pod, "status")["phase"].(string)
	switch phase {
	case "Running":
		return "running"
	case "Pending":
		return "pending"
	case "Succeeded":
		return "succeeded"
	case "Failed":
		return "failed"
	case "":
		return "unknown"
	default:
		return "unknown"
	}
}

func observationFor(user policy.User, namespace, workspaceID, objectName, uid, state string, pod map[string]any, now time.Time) policy.Observation {
	return policy.Observation{
		WorkspaceID: workspaceID,
		CoderUserID: user.UserID,
		Namespace:   namespace,
		Kind:        "pod",
		Name:        objectName,
		UID:         uid,
		State:       state,
		CPU:         podCPU(pod),
		Memory:      podMemory(pod),
		GPUStandard: podGPU(pod),
		ObservedAt:  now,
		Source:      "kubernetes",
	}
}

func (c *Controller) loadState(ctx context.Context) (State, error) {
	if c.Store == nil {
		return State{Observed: map[string]Observed{}}, nil
	}
	state, err := c.Store.Load(ctx)
	if state.Observed == nil {
		state.Observed = map[string]Observed{}
	}
	return state, err
}

func name(meta map[string]any) string {
	value, _ := meta["name"].(string)
	return value
}

func podCPU(pod map[string]any) int64 {
	return sumContainers(pod, func(requests map[string]any) int64 {
		value, _ := project.ParseMilliCPU(stringOf(requests["cpu"]))
		return value
	})
}

func podMemory(pod map[string]any) int64 {
	return sumContainers(pod, func(requests map[string]any) int64 {
		value, _ := project.ParseMemoryBytes(stringOf(requests["memory"]))
		return value
	})
}

func podGPU(pod map[string]any) int {
	spec := nestedMap(pod, "spec")
	total := 0
	for _, item := range asSlice(spec["containers"]) {
		container, ok := item.(map[string]any)
		if !ok {
			continue
		}
		limits := nestedMap(nestedMap(container, "resources"), "limits")
		total += intOf(limits["nvidia.com/gpu"])
	}
	return total
}

func sumContainers(pod map[string]any, value func(map[string]any) int64) int64 {
	spec := nestedMap(pod, "spec")
	var total int64
	for _, item := range asSlice(spec["containers"]) {
		container, ok := item.(map[string]any)
		if !ok {
			continue
		}
		total += value(nestedMap(nestedMap(container, "resources"), "requests"))
	}
	return total
}

func asSlice(v any) []any {
	items, _ := v.([]any)
	return items
}

func stringOf(v any) string {
	s, _ := v.(string)
	return s
}

func intOf(v any) int {
	switch value := v.(type) {
	case string:
		parsed, err := strconv.Atoi(value)
		if err != nil {
			return 0
		}
		return parsed
	case float64:
		return int(value)
	}
	return 0
}

func nestedMap(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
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
	if _, err := c.Policy.DesiredState(ctx, 0); err != nil {
		return fmt.Errorf("policy service: %w", err)
	}
	return nil
}

// desiredUser maps the frozen projection onto the renderer's input.
func desiredExchange(ex *policy.ExchangeProjection) *desired.Exchange {
	if ex == nil {
		return nil
	}
	return &desired.Exchange{StorageID: ex.StorageID, Claim: ex.Claim, PosixUID: ex.PosixUID,
		CapacityBytes: ex.CapacityBytes, Generation: ex.Generation, Phase: ex.Phase,
		PVCUID: ex.PVCUID, VolumeHandle: ex.VolumeHandle, FullAccountDisabled: ex.FullAccountDisabled}
}

func (c *Controller) verifyExchange(ctx context.Context, user policy.User) error {
	ex := user.Exchange
	if ex == nil {
		return nil
	}
	if user.Home.UID != nil && *user.Home.UID != ex.PosixUID {
		return fmt.Errorf("exchange posix uid does not match the Home uid")
	}
	pvc, found, err := c.Client.GetObject(ctx, project.PVClaimResource, user.Namespace, ex.Claim)
	if err != nil {
		return fmt.Errorf("read exchange claim: %w", err)
	}
	if !found {
		return fmt.Errorf("exchange claim %q is missing", ex.Claim)
	}
	if stringValue(nestedMap(pvc, "metadata")["uid"]) != ex.PVCUID {
		return fmt.Errorf("exchange claim UID does not match the observed binding")
	}
	pvcMeta := nestedMap(pvc, "metadata")
	if owner := stringValue(nestedMap(pvcMeta, "labels")[project.OwnerIDLabel]); owner != user.UserID {
		return fmt.Errorf("exchange claim owner label does not match")
	}
	if storageID := stringValue(nestedMap(pvcMeta, "annotations")[project.ExchangeStorageAnno]); storageID != ex.StorageID {
		return fmt.Errorf("exchange claim storage-id annotation does not match")
	}
	spec := nestedMap(pvc, "spec")
	if stringValue(spec["storageClassName"]) != project.ExchangeStorageClass ||
		!containsString(spec["accessModes"], "ReadWriteMany") {
		return fmt.Errorf("exchange claim is not the Longhorn RWX class")
	}
	pvName := stringValue(spec["volumeName"])
	if !strings.HasPrefix(pvName, "pvc-") {
		return fmt.Errorf("exchange claim must bind a dynamic pvc-* PV")
	}
	if phase := stringValue(nestedMap(pvc, "status")["phase"]); phase != "Bound" {
		return fmt.Errorf("exchange claim is not Bound")
	}
	resources := nestedMap(nestedMap(pvc, "spec"), "resources")
	requests := nestedMap(resources, "requests")
	capacityRaw := stringValue(requests["storage"])
	if capacityRaw == "" {
		return fmt.Errorf("exchange claim capacity is missing")
	}
	if capBytes, err := project.ParseMemoryBytes(capacityRaw); err != nil || capBytes != desired.ExchangeCapacityBytes {
		return fmt.Errorf("exchange claim capacity is not %d bytes", desired.ExchangeCapacityBytes)
	}
	pv, found, err := c.Client.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil {
		return fmt.Errorf("read exchange PV: %w", err)
	}
	if !found || stringValue(nestedMap(pv, "metadata")["name"]) != pvName {
		return fmt.Errorf("exchange PV %q is missing", pvName)
	}
	pvSpec := nestedMap(pv, "spec")
	claimRef := nestedMap(pvSpec, "claimRef")
	if stringValue(claimRef["namespace"]) != user.Namespace || stringValue(claimRef["name"]) != ex.Claim ||
		stringValue(claimRef["uid"]) != ex.PVCUID {
		return fmt.Errorf("exchange PV claimRef does not match the current claim")
	}
	if stringValue(pvSpec["storageClassName"]) != project.ExchangeStorageClass ||
		stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" ||
		!containsString(pvSpec["accessModes"], "ReadWriteMany") {
		return fmt.Errorf("exchange PV is not a Retain RWX exchange volume")
	}
	csi := nestedMap(pvSpec, "csi")
	if stringValue(csi["driver"]) != "driver.longhorn.io" || stringValue(csi["volumeHandle"]) != ex.VolumeHandle {
		return fmt.Errorf("exchange PV CSI binding does not match")
	}
	if capBytes, err := project.ParseMemoryBytes(stringValue(nestedMap(pvSpec, "capacity")["storage"])); err != nil || capBytes != desired.ExchangeCapacityBytes {
		return fmt.Errorf("exchange PV capacity is not %d bytes", desired.ExchangeCapacityBytes)
	}
	return nil
}

func (c *Controller) exchangeMountState(ctx context.Context, user policy.User) (string, error) {
	pods, err := c.Client.ListObjects(ctx, project.PodResource, user.Namespace, "")
	if err != nil {
		return "", err
	}
	for _, pod := range pods {
		volumes, _ := nestedMap(pod, "spec")["volumes"].([]any)
		for _, raw := range volumes {
			volume, _ := raw.(map[string]any)
			claimRef, _ := volume["persistentVolumeClaim"].(map[string]any)
			if stringValue(claimRef["claimName"]) == user.Exchange.Claim {
				return "old-mount-present", nil
			}
		}
	}
	return "old-mount-absent", nil
}

func desiredUser(user policy.User) desired.User {
	q := user.Quota
	return desired.User{
		UserID:    user.UserID,
		Username:  user.Username,
		Status:    user.Status,
		Tier:      user.Tier,
		Revision:  user.Revision,
		HomeReady: user.Home.Ready,
		Quota: desired.Quota{
			CPUMillicores:    q.CPUMillicores,
			MemoryBytes:      q.MemoryBytes,
			GPUTotal:         q.GPUTotal,
			GPUStandard:      q.GPUStandard,
			GPUPremium:       q.GPUPremium,
			Pods:             q.Pods,
			ScratchBytes:     q.EphemeralStorageByte,
			HomeStorageBytes: q.HomeStorageBytes,
		},
		Home: desired.Home{Claim: user.Home.Claim, Volume: user.Home.Volume, Ready: user.Home.Ready,
			BackendKind: user.Home.BackendKind, StorageClass: user.Home.StorageClass,
			CSIDriver: user.Home.CSIDriver, Requested: homeRequested(user.Home), Enforce: user.Home.Enforce,
			UID: homeInt64(user.Home.UID), GID: homeInt64(user.Home.GID), Initialized: user.Home.Initialized, BackupEnabled: user.Home.BackupEnabled,
			BackupFrequency: user.Home.BackupFrequency},
		Scratch:            desired.Scratch{StorageClass: user.Scratch.StorageClass, MaxGiB: user.Scratch.MaxGiB},
		SSD:                desiredSSD(user.SSD),
		Exchange:           desiredExchange(user.Exchange),
		PublicVolumeClaims: user.PublicVolumeClaims,
	}
}

func homeInt64(value *int64) int64 {
	if value == nil {
		return 0
	}
	return *value
}

func homeRequested(home policy.HomeProjection) int64 {
	if home.RequestedBytes != nil {
		return *home.RequestedBytes
	}
	if home.HardLimitBytes != nil {
		return *home.HardLimitBytes
	}
	return 0
}

func desiredSSD(ssd *policy.SSDProjection) *desired.SSD {
	if ssd == nil {
		return nil
	}
	out := &desired.SSD{SpaceID: ssd.SpaceID, OwnerID: ssd.OwnerID, Status: ssd.Status,
		BackendReady: ssd.BackendReady, BindingReady: ssd.BindingReady,
		Claim: ssd.Claim, PV: ssd.PV, NFSServer: ssd.NFSServer, NFSPath: ssd.NFSPath,
		Revision: ssd.Revision}
	if ssd.UID != nil {
		out.UID = int64(*ssd.UID)
	}
	if ssd.GID != nil {
		out.GID = int64(*ssd.GID)
	}
	if ssd.DesiredBytes != nil {
		out.DesiredBytes = *ssd.DesiredBytes
	}
	if ssd.Capacity != nil {
		out.CapacityBytes = *ssd.Capacity
	}
	return out
}

var _ = strings.TrimSpace
