// Package controller projects the trusted desired state into Kubernetes and
// reports the observed result back to the policy backend.
//
// The controller never deletes namespaces: a retiring account keeps its home
// claim and backend data until the storage service removes it. Namespaces that
// leave the desired state are only labelled, never garbage collected.
package controller

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"sort"
	"time"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

// Status is the per-user reconciliation result reported to the backend.
type Status struct {
	UserID    string `json:"user_id"`
	Namespace string `json:"namespace"`
	Tier      string `json:"tier"`
	Suspended bool   `json:"suspended"`
	Ready     bool   `json:"ready"`
	Message   string `json:"message,omitempty"`
	Applied   int    `json:"applied"`
}

// Controller reconciles the projected objects.
type Controller struct {
	Client   *kube.Client
	Source   desired.Source
	Interval time.Duration
	Logger   *slog.Logger
	Now      func() time.Time
	// Reporter is optional; a failure is logged but never blocks reconciliation.
	Reporter func(ctx context.Context, statuses []Status) error
}

// Run reconciles once and then on a fixed interval until ctx is cancelled.
func (c *Controller) Run(ctx context.Context) error {
	if c.Interval <= 0 {
		c.Interval = 30 * time.Second
	}
	ticker := time.NewTicker(c.Interval)
	defer ticker.Stop()
	for {
		statuses, err := c.Reconcile(ctx)
		if err != nil {
			c.logger().Error("reconcile failed", "error", err)
		} else {
			c.logger().Info("reconcile complete", "users", len(statuses))
		}
		if c.Reporter != nil && len(statuses) > 0 {
			if err := c.Reporter(ctx, statuses); err != nil {
				c.logger().Warn("report status failed", "error", err)
			}
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

// Reconcile performs one full pass.
func (c *Controller) Reconcile(ctx context.Context) ([]Status, error) {
	state, err := c.Source.Load(ctx)
	if err != nil {
		// Without trusted state nothing may be changed.
		return nil, fmt.Errorf("load desired state: %w", err)
	}
	statuses := make([]Status, 0, len(state.Users))
	var errs []error
	for _, user := range state.Sorted() {
		status, err := c.reconcileUser(ctx, state, user)
		if err != nil {
			status.Message = err.Error()
			errs = append(errs, fmt.Errorf("user %s: %w", user.UserID, err))
		}
		statuses = append(statuses, status)
	}
	if err := c.retire(ctx, state); err != nil {
		errs = append(errs, err)
	}
	return statuses, errors.Join(errs...)
}

func (c *Controller) reconcileUser(ctx context.Context, state *desired.State, user desired.User) (Status, error) {
	status := Status{
		UserID:    user.UserID,
		Namespace: desired.Namespace(user.UserID),
		Tier:      user.Tier,
		Suspended: user.Status == desired.StatusSuspended,
	}
	objects := project.UserObjects(state, user)
	for _, obj := range objects {
		if _, err := c.Client.ApplyObject(ctx, project.FieldManager, obj.Resource, obj.Namespace, obj.Name, obj.Body); err != nil {
			return status, fmt.Errorf("apply %s/%s: %w", obj.Resource.Plural, obj.Name, err)
		}
		status.Applied++
	}
	// The default service account must never hand a workspace API credentials.
	if _, err := c.Client.PatchObject(ctx, project.ServiceAccountRes, status.Namespace, "default", map[string]any{
		"automountServiceAccountToken": false,
	}); err != nil {
		return status, fmt.Errorf("disable default service account token: %w", err)
	}
	status.Ready = true
	return status, nil
}

// retire labels namespaces whose owner left the desired state. It never
// deletes a namespace or a claim, so personal data survives account closure.
func (c *Controller) retire(ctx context.Context, state *desired.State) error {
	namespaces, err := c.Client.ListObjects(ctx, project.NamespaceResource, "", project.ManagedByLabel+"="+project.ManagedByValue)
	if err != nil {
		return fmt.Errorf("list managed namespaces: %w", err)
	}
	active := map[string]bool{}
	for _, user := range state.Users {
		active[desired.Namespace(user.UserID)] = true
	}
	var errs []error
	retired := 0
	for _, ns := range namespaces {
		meta := nestedMap(ns, "metadata")
		name, _ := meta["name"].(string)
		if name == "" || active[name] {
			continue
		}
		labels := nestedMap(meta, "labels")
		if labels[project.RetiredLabel] == "true" {
			continue
		}
		if _, err := c.Client.PatchObject(ctx, project.NamespaceResource, "", name, map[string]any{
			"metadata": map[string]any{
				"labels": map[string]any{project.RetiredLabel: "true"},
			},
		}); err != nil {
			errs = append(errs, fmt.Errorf("retire namespace %s: %w", name, err))
			continue
		}
		retired++
	}
	if retired > 0 {
		c.logger().Info("retired namespaces", "count", retired)
	}
	return errors.Join(errs...)
}

// Ready reports whether the API server answers and a snapshot can be loaded.
func (c *Controller) Ready(ctx context.Context) error {
	if _, err := c.Source.Load(ctx); err != nil {
		return fmt.Errorf("desired state unavailable: %w", err)
	}
	if _, err := c.Client.ServerVersion(ctx); err != nil {
		return fmt.Errorf("kubernetes api unavailable: %w", err)
	}
	return nil
}

// Namespaces returns the managed namespaces, for diagnostics and reporting.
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

func (c *Controller) logger() *slog.Logger {
	if c.Logger != nil {
		return c.Logger
	}
	return slog.Default()
}

func nestedMap(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
}
