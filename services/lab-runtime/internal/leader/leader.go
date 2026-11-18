// Package leader implements single-writer election with a coordination.k8s.io
// Lease.
//
// The controller projects state with server-side apply, which has no
// compare-and-swap. Two replicas could therefore interleave an older snapshot
// after a newer one. A lease with a resourceVersion-checked update makes the
// write path single-writer; the revision guard in the controller is the second
// line of defence.
package leader

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
)

// LeaseResource is the coordination API resource.
var LeaseResource = kube.GroupVersion("coordination.k8s.io", "v1", "leases")

// Elector acquires and renews a lease.
type Elector struct {
	Client    *kube.Client
	Namespace string
	Name      string
	Identity  string
	// LeaseDuration is how long a holder is trusted without renewing.
	LeaseDuration time.Duration
	// RenewInterval must be shorter than LeaseDuration.
	RenewInterval time.Duration
	Logger        *slog.Logger
	Now           func() time.Time
}

func (e *Elector) now() time.Time {
	if e.Now != nil {
		return e.Now().UTC()
	}
	return time.Now().UTC()
}

func (e *Elector) logger() *slog.Logger {
	if e.Logger != nil {
		return e.Logger
	}
	return slog.Default()
}

func (e *Elector) identity() string {
	if e.Identity != "" {
		return e.Identity
	}
	host, _ := os.Hostname()
	return host
}

func (e *Elector) leaseDuration() time.Duration {
	if e.LeaseDuration > 0 {
		return e.LeaseDuration
	}
	return 30 * time.Second
}

func (e *Elector) renewInterval() time.Duration {
	if e.RenewInterval > 0 {
		return e.RenewInterval
	}
	return 10 * time.Second
}

// IsLeader reports whether the current holder is us and still fresh.
func (e *Elector) IsLeader(ctx context.Context) (bool, error) {
	obj, found, err := e.Client.GetObject(ctx, LeaseResource, e.Namespace, e.Name)
	if err != nil {
		return false, err
	}
	if !found {
		return false, nil
	}
	holder, renew, _ := leaseFields(obj)
	if holder != e.identity() {
		return false, nil
	}
	return e.now().Before(renew.Add(e.leaseDuration())), nil
}

// Acquire tries to become or stay the leader. It returns true only when this
// process holds a lease it just renewed.
func (e *Elector) Acquire(ctx context.Context) (bool, error) {
	identity := e.identity()
	now := e.now()
	obj, found, err := e.Client.GetObject(ctx, LeaseResource, e.Namespace, e.Name)
	if err != nil {
		return false, err
	}
	if !found {
		lease := e.leaseObject(identity, now, "")
		if _, err := e.Client.CreateObject(ctx, LeaseResource, e.Namespace, lease); err != nil {
			if kube.IsAlreadyExists(err) {
				// Someone else created it first; retry on the next interval.
				return false, nil
			}
			return false, fmt.Errorf("create leader lease: %w", err)
		}
		e.logger().Info("acquired leader lease", "lease", e.Namespace+"/"+e.Name)
		return true, nil
	}

	holder, renew, resourceVersion := leaseFields(obj)
	fresh := now.Before(renew.Add(e.leaseDuration()))
	switch {
	case holder == identity:
		// Renew with an optimistic concurrency check.
		lease := e.leaseObject(identity, now, resourceVersion)
		if _, err := e.Client.UpdateObject(ctx, LeaseResource, e.Namespace, e.Name, lease); err != nil {
			return false, fmt.Errorf("renew lease: %w", err)
		}
		return true, nil
	case !fresh:
		// Take over an expired lease. resourceVersion makes this a CAS.
		lease := e.leaseObject(identity, now, resourceVersion)
		if _, err := e.Client.UpdateObject(ctx, LeaseResource, e.Namespace, e.Name, lease); err != nil {
			e.logger().Info("lost the takeover race", "holder", holder, "error", err)
			return false, nil
		}
		e.logger().Info("took over expired lease", "previous_holder", holder)
		return true, nil
	default:
		return false, nil
	}
}

// writer owns the cancellable context of the single active reconcile loop.
type writer struct {
	cancel context.CancelFunc
}

func (w *writer) start(ctx context.Context, fn func(context.Context) error) {
	runCtx, cancel := context.WithCancel(ctx)
	w.cancel = cancel
	go func() {
		if err := fn(runCtx); err != nil && !errors.Is(err, context.Canceled) {
			slog.Default().Error("leader workload stopped", "error", err)
		}
	}()
}

func (w *writer) stop() {
	if w.cancel != nil {
		w.cancel()
		w.cancel = nil
	}
}

// Run acquires the lease, runs fn while it is held, and stops fn when the lease
// is lost or ctx is cancelled. It never runs two instances of fn at once.
func (e *Elector) Run(ctx context.Context, fn func(context.Context) error) error {
	var active writer
	defer active.stop()

	ticker := time.NewTicker(e.renewInterval())
	defer ticker.Stop()
	for {
		ok, err := e.Acquire(ctx)
		if err != nil {
			e.logger().Warn("lease acquisition failed", "error", err)
		}
		if ok && active.cancel == nil {
			active.start(ctx, fn)
		}
		if !ok && active.cancel != nil {
			e.logger().Warn("lost leadership; stopping the writer")
			active.stop()
		}
		select {
		case <-ctx.Done():
			active.stop()
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

// leaseObject builds the Lease body. resourceVersion is empty on create.
func (e *Elector) leaseObject(identity string, now time.Time, resourceVersion string) map[string]any {
	// coordination/v1 Lease times are metav1.MicroTime: UTC with exactly six
	// fractional digits. RFC3339Nano emits nine and the API server rejects it.
	stamp := now.UTC().Format("2006-01-02T15:04:05.000000Z")
	metadata := map[string]any{
		"name":      e.Name,
		"namespace": e.Namespace,
		"labels":    map[string]any{"app.kubernetes.io/name": "lab-runtime"},
	}
	if resourceVersion != "" {
		metadata["resourceVersion"] = resourceVersion
	}
	return map[string]any{
		"apiVersion": "coordination.k8s.io/v1",
		"kind":       "Lease",
		"metadata":   metadata,
		"spec": map[string]any{
			"holderIdentity":       identity,
			"leaseDurationSeconds": int(e.leaseDuration().Seconds()),
			"acquireTime":          stamp,
			"renewTime":            stamp,
			"leaseTransitions":     0,
		},
	}
}

func leaseFields(obj map[string]any) (holder string, renewTime time.Time, resourceVersion string) {
	if meta, ok := obj["metadata"].(map[string]any); ok {
		resourceVersion, _ = meta["resourceVersion"].(string)
	}
	spec, _ := obj["spec"].(map[string]any)
	if spec == nil {
		return "", time.Time{}, resourceVersion
	}
	holder, _ = spec["holderIdentity"].(string)
	if raw, ok := spec["renewTime"].(string); ok {
		if parsed, err := time.Parse(time.RFC3339Nano, raw); err == nil {
			renewTime = parsed
		}
	}
	return holder, renewTime, resourceVersion
}
