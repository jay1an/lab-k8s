// Package controller projects the trusted per-user state into Kubernetes and
// reports the observed reality back to the policy service.
//
// Ordering matters: a brand new account gets its namespace, control objects and
// an explicitly zero compute quota first, and only then a home. NamespaceReady
// and HomeReady are separate flags.
package controller

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Directory supplies the accounts the controller reconciles.
//
// W2's v1.0 contract has no bulk desired-state endpoint, so the account list is
// a bootstrap file until v1.1 adds one. Every field that decides access (tier,
// budget, revision, home readiness) is fetched per user from the policy service.
type Directory interface {
	Users(ctx context.Context) ([]string, error)
	Name() string
}

// FileDirectory reads a JSON array or newline separated list of UUIDs.
type FileDirectory struct {
	Path string
}

func (f FileDirectory) Name() string { return "file:" + f.Path }

func (f FileDirectory) Users(context.Context) ([]string, error) {
	raw, err := os.ReadFile(f.Path)
	if err != nil {
		return nil, fmt.Errorf("read user directory: %w", err)
	}
	ids := parseIDs(raw)
	if len(ids) == 0 {
		return nil, fmt.Errorf("user directory %s contains no user ids", f.Path)
	}
	return ids, nil
}

func parseIDs(raw []byte) []string {
	var list []string
	if err := json.Unmarshal(raw, &list); err == nil {
		return dedupe(list)
	}
	var object struct {
		Users []string `json:"users"`
	}
	if err := json.Unmarshal(raw, &object); err == nil && len(object.Users) > 0 {
		return dedupe(object.Users)
	}
	return dedupe(strings.Fields(string(raw)))
}

func dedupe(in []string) []string {
	seen := map[string]bool{}
	out := make([]string, 0, len(in))
	for _, item := range in {
		item = strings.TrimSpace(item)
		if item == "" || seen[item] {
			continue
		}
		seen[item] = true
		out = append(out, item)
	}
	sort.Strings(out)
	return out
}

// Controller projects state and reports observations.
type Controller struct {
	Client    *kube.Client
	Policy    *policy.Client
	Directory Directory
	Logger    *slog.Logger
	Now       func() time.Time
	Interval  time.Duration

	// StatusURL enables the v1.1 NamespaceReady report. Empty by default: W2's
	// v1.0 contract has no such route, so readiness is recorded on the
	// namespace annotation and exposed through metrics instead.
	StatusURL string

	mu       sync.Mutex
	observed map[string]observedWorkspace
	stats    Stats
}

type observedWorkspace struct {
	WorkspaceID string
	Namespace   string
	UserID      string
	LastSeen    time.Time
}

// Stats is a snapshot of controller counters.
type Stats struct {
	Reconciles   int64 `json:"reconciles"`
	Applied      int64 `json:"applied"`
	StaleSkipped int64 `json:"stale_skipped"`
	Namespaces   int   `json:"namespaces"`
	Observed     int   `json:"observed_workspaces"`
	Reported     int64 `json:"usage_entries_reported"`
	Released     int64 `json:"released"`
	Errors       int64 `json:"errors"`
}

func (c *Controller) Stats() Stats {
	c.mu.Lock()
	defer c.mu.Unlock()
	out := c.stats
	out.Observed = len(c.observed)
	return out
}

// Run reconciles once and then on an interval.
func (c *Controller) Run(ctx context.Context) error {
	if c.Interval <= 0 {
		c.Interval = 30 * time.Second
	}
	ticker := time.NewTicker(c.Interval)
	defer ticker.Stop()
	for {
		if _, err := c.Reconcile(ctx); err != nil {
			c.logger().Error("reconcile failed", "error", err)
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

// Reconcile performs one full pass: project every account, then report what is
// actually running.
func (c *Controller) Reconcile(ctx context.Context) ([]Status, error) {
	if c.Policy == nil {
		return nil, errors.New("no policy client configured")
	}
	if c.Directory == nil {
		return nil, errors.New("no user directory configured")
	}
	users, err := c.Directory.Users(ctx)
	if err != nil {
		return nil, err
	}
	statuses := make([]Status, 0, len(users))
	var errs []error
	for _, userID := range users {
		status, err := c.reconcileUser(ctx, userID)
		if err != nil {
			status.Message = err.Error()
			errs = append(errs, fmt.Errorf("user %s: %w", userID, err))
		}
		statuses = append(statuses, status)
	}
	if err := c.reportObserved(ctx); err != nil {
		errs = append(errs, fmt.Errorf("report usage: %w", err))
	}
	c.mu.Lock()
	c.stats.Reconciles++
	c.stats.Namespaces = len(statuses)
	if len(errs) > 0 {
		c.stats.Errors++
	}
	c.mu.Unlock()
	return statuses, errors.Join(errs...)
}

func (c *Controller) reconcileUser(ctx context.Context, userID string) (Status, error) {
	namespace := desired.Namespace(userID)
	status := Status{UserID: userID, Namespace: namespace}

	projected, err := c.Policy.NamespaceDesired(ctx, userID)
	if err != nil {
		var pErr *policy.Error
		if errors.As(err, &pErr) && pErr.NotFound() {
			// Unknown account: nothing to project and nothing to delete.
			status.Message = "policy has no record for this account"
			return status, nil
		}
		return status, fmt.Errorf("fetch desired state: %w", err)
	}
	if projected.Namespace != "" && projected.Namespace != namespace {
		// B01 drift: the ADR freezes coder-u-<full uuid>. Keep the frozen name
		// and report the mismatch instead of adopting another prefix.
		c.logger().Warn("policy namespace differs from the frozen naming rule",
			"user", userID, "policy", projected.Namespace, "used", namespace)
		status.Message = "namespace naming drift: policy returned " + projected.Namespace
	}

	snapshot, err := c.Policy.Snapshot(ctx, userID)
	if err != nil {
		return status, fmt.Errorf("fetch snapshot: %w", err)
	}

	user := desired.User{
		UserID:    userID,
		Username:  snapshot.Subject.Username,
		Status:    snapshot.Subject.Status,
		Tier:      snapshot.Subject.Tier,
		Revision:  projected.Revision,
		HomeReady: snapshot.HomeReady,
		Quota:     quotaFromBudget(projected.Quota),
		Home:      desired.Home{Claim: homeClaim(userID), Ready: snapshot.HomeReady},
	}
	if user.Status == "" {
		user.Status = desired.StatusActive
	}
	if user.Tier == "" {
		user.Tier = desired.TierBasic
	}
	if err := user.Validate(); err != nil {
		return status, err
	}

	stale, current, err := c.staleRevision(ctx, namespace, projected.Revision)
	if err != nil {
		return status, err
	}
	if stale {
		c.mu.Lock()
		c.stats.StaleSkipped++
		c.mu.Unlock()
		status.Ready = true
		status.HomeReady = user.HomeReady
		status.Revision = current
		status.Message = fmt.Sprintf("stale snapshot: revision %d < applied %d", projected.Revision, current)
		return status, nil
	}

	state := &desired.State{
		Version:     1,
		GeneratedAt: c.now(),
		Provisioner: desired.Provisioner{
			Namespace:      envOr("LAB_PROVISIONER_NAMESPACE", "lab-coder-pilot"),
			ServiceAccount: envOr("LAB_PROVISIONER_SERVICE_ACCOUNT", "coder"),
			ClusterRole:    "lab-runtime-provisioner",
		},
		Coder: desired.Coder{
			Namespace:   envOr("LAB_CODER_NAMESPACE", "lab-coder-pilot"),
			ServicePort: envInt("LAB_CODER_PORT", 18443),
		},
	}
	for _, obj := range project.UserObjects(state, user) {
		if _, err := c.Client.ApplyObject(ctx, project.FieldManager, obj.Resource, obj.Namespace, obj.Name, obj.Body); err != nil {
			return status, fmt.Errorf("apply %s/%s: %w", obj.Resource.Plural, obj.Name, err)
		}
		status.Applied++
	}
	if _, err := c.Client.PatchObject(ctx, project.ServiceAccountRes, namespace, "default", map[string]any{
		"automountServiceAccountToken": false,
	}); err != nil {
		return status, fmt.Errorf("disable default service account token: %w", err)
	}
	status.Ready = true
	status.HomeReady = user.HomeReady
	status.Revision = projected.Revision
	status.Tier = user.Tier

	c.mu.Lock()
	c.stats.Applied += int64(status.Applied)
	c.mu.Unlock()

	if c.StatusURL != "" {
		if err := c.reportNamespaceStatus(ctx, status); err != nil {
			c.logger().Warn("namespace status report failed", "user", userID, "error", err)
		}
	}
	return status, nil
}

// staleRevision refuses a snapshot older than the revision already recorded on
// the namespace, so a restarted or lagging replica cannot roll quota backwards.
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

// reportObserved sends the live pod set to the policy service and releases the
// capacity of workspaces that disappeared while we were watching.
func (c *Controller) reportObserved(ctx context.Context) error {
	pods, err := c.Client.ListObjects(ctx, project.PodResource, "", project.ManagedByLabel+"="+project.ManagedByValue)
	if err != nil {
		return fmt.Errorf("list managed pods: %w", err)
	}
	now := c.now()
	live := map[string]bool{}
	entries := make([]policy.UsageEntry, 0, len(pods))
	for _, pod := range pods {
		meta := nestedMap(pod, "metadata")
		namespace, _ := meta["namespace"].(string)
		labels := nestedMap(meta, "labels")
		workspaceID, _ := labels[project.WorkspaceIDLabel].(string)
		if workspaceID == "" {
			continue
		}
		owner, _ := labels[project.OwnerIDLabel].(string)
		if owner == "" {
			owner, _ = strings.CutPrefix(namespace, "coder-u-")
		}
		if owner == "" {
			continue
		}
		phase, _ := nestedMap(pod, "status")["phase"].(string)
		if phase == "Succeeded" || phase == "Failed" {
			continue
		}
		// Pending, Running and Terminating pods all hold their quota until the
		// object is gone, so all of them are reported.
		live[workspaceID] = true
		c.mu.Lock()
		if c.observed == nil {
			c.observed = map[string]observedWorkspace{}
		}
		c.observed[workspaceID] = observedWorkspace{WorkspaceID: workspaceID, Namespace: namespace, UserID: owner, LastSeen: now}
		c.mu.Unlock()
		entries = append(entries, policy.UsageEntry{
			WorkspaceID: workspaceID,
			CoderUserID: owner,
			Namespace:   namespace,
			Spec:        podSpecOf(pod),
			Source:      "lab-runtime-observer",
			ObservedAt:  now,
		})
	}
	if len(entries) > 0 {
		if _, err := c.Policy.ReportUsage(ctx, entries); err != nil {
			return err
		}
		c.mu.Lock()
		c.stats.Reported += int64(len(entries))
		c.mu.Unlock()
	}

	c.mu.Lock()
	gone := make([]observedWorkspace, 0)
	for id, seen := range c.observed {
		if !live[id] {
			gone = append(gone, seen)
			delete(c.observed, id)
		}
	}
	c.mu.Unlock()
	for _, ws := range gone {
		if _, err := c.Policy.ReleaseWorkspace(ctx, ws.WorkspaceID, policy.ReleaseStopped); err != nil {
			return fmt.Errorf("release workspace %s: %w", ws.WorkspaceID, err)
		}
		c.mu.Lock()
		c.stats.Released++
		c.mu.Unlock()
	}
	return nil
}

// Status is the per-account reconciliation result.
type Status struct {
	UserID    string `json:"user_id"`
	Namespace string `json:"namespace"`
	Tier      string `json:"tier"`
	Revision  int64  `json:"revision"`
	HomeReady bool   `json:"home_ready"`
	Ready     bool   `json:"ready"`
	Applied   int    `json:"applied"`
	Message   string `json:"message,omitempty"`
}

// Ready reports whether the controller can reconcile at all.
func (c *Controller) Ready(ctx context.Context) error {
	if c.Policy == nil {
		return errors.New("policy client not configured")
	}
	if c.Directory == nil {
		return errors.New("no user directory configured")
	}
	if _, err := c.Directory.Users(ctx); err != nil {
		return fmt.Errorf("user directory: %w", err)
	}
	if _, err := c.Client.ServerVersion(ctx); err != nil {
		return fmt.Errorf("kubernetes api: %w", err)
	}
	return nil
}

// Namespaces lists managed namespaces.
func (c *Controller) Namespaces(ctx context.Context) ([]string, error) {
	items, err := c.Client.ListObjects(ctx, project.NamespaceResource, "", project.ManagedByLabel+"="+project.ManagedByValue)
	if err != nil {
		return nil, err
	}
	out := make([]string, 0, len(items))
	for _, item := range items {
		if name, ok := nestedMap(item, "metadata")["name"].(string); ok {
			out = append(out, name)
		}
	}
	sort.Strings(out)
	return out, nil
}

func (c *Controller) reportNamespaceStatus(ctx context.Context, status Status) error {
	body := map[string]any{
		"namespace":  status.Namespace,
		"ready":      status.Ready,
		"home_ready": status.HomeReady,
		"revision":   status.Revision,
		"applied":    status.Applied,
	}
	_, err := c.Policy.PostJSON(ctx, "/internal/v1/namespaces/"+status.Namespace+"/status", body, nil)
	return err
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

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func envInt(key string, fallback int) int {
	if raw := os.Getenv(key); raw != "" {
		if parsed, err := strconv.Atoi(raw); err == nil {
			return parsed
		}
	}
	return fallback
}

// homeClaim follows the frozen PVC rule: home-<uuid32>.
func homeClaim(userID string) string {
	return "home-" + strings.ReplaceAll(userID, "-", "")
}

func quotaFromBudget(b policy.Budget) desired.Quota {
	cpu, memory, gpuStandard, gpuPremium, workspaces, scratch := b.Value()
	return desired.Quota{
		CPUMillicores: cpu,
		MemoryBytes:   memory,
		GPUTotal:      gpuStandard + gpuPremium,
		GPUStandard:   gpuStandard,
		GPUPremium:    gpuPremium,
		Pods:          workspaces,
		ScratchBytes:  scratch,
	}
}

// podSpecOf sums the effective requests of a running workload.
func podSpecOf(pod map[string]any) policy.Spec {
	spec := nestedMap(pod, "spec")
	sum := func(items []any) policy.Spec {
		out := policy.Spec{}
		for _, item := range items {
			container, ok := item.(map[string]any)
			if !ok {
				continue
			}
			resources := nestedMap(container, "resources")
			requests := nestedMap(resources, "requests")
			limits := nestedMap(resources, "limits")
			cpu, _ := project.ParseMilliCPU(stringOf(requests["cpu"]))
			memory, _ := project.ParseMemoryBytes(stringOf(requests["memory"]))
			out.CPUMillicores += cpu
			out.MemoryBytes += memory
			out.GPUStandard += intOf(limits["nvidia.com/gpu"])
		}
		return out
	}
	app := sum(asSlice(spec["containers"]))
	initSpec := sum(asSlice(spec["initContainers"]))
	return policy.Spec{
		CPUMillicores: maxInt64(app.CPUMillicores, initSpec.CPUMillicores),
		MemoryBytes:   maxInt64(app.MemoryBytes, initSpec.MemoryBytes),
		GPUStandard:   maxInt(app.GPUStandard, initSpec.GPUStandard),
	}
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

func maxInt64(a, b int64) int64 {
	if a > b {
		return a
	}
	return b
}

func maxInt(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func nestedMap(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
}
