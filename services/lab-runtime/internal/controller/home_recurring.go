package controller

import (
	"context"
	"fmt"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

var longhornRecurringJobResource = kube.GroupVersion("longhorn.io", "v1beta2", "recurringjobs")

// syncHomeRecurringJob maps the user's automatic backup setting to one standard
// Longhorn RecurringJob. Disabling removes only the schedule, never backups.
func (c *Controller) syncHomeRecurringJob(ctx context.Context, user policy.User) error {
	if !user.Home.BackupEnabled || user.Home.BackupFrequency == "" || user.Home.BackupFrequency == "manual" {
		return c.Client.DeleteObject(ctx, longhornRecurringJobResource,
			c.longhornNamespace(), "lab-home-"+plainUUID(user.UserID))
	}
	cron := map[string]string{"hourly": "0 * * * *", "daily": "0 0 * * *", "weekly": "0 0 * * 0"}[user.Home.BackupFrequency]
	if cron == "" {
		return fmt.Errorf("unsupported Home backup frequency %q", user.Home.BackupFrequency)
	}
	name := "lab-home-" + plainUUID(user.UserID)
	job := map[string]any{"apiVersion": "longhorn.io/v1beta2", "kind": "RecurringJob",
		"metadata": map[string]any{"name": name, "namespace": c.longhornNamespace(),
			"labels": map[string]any{"lab.example/owner-id": user.UserID, "lab.example/home-backup": "true"}},
		"spec": map[string]any{"name": name, "task": "backup", "cron": cron, "retain": 84,
			"concurrency": 1, "groups": []any{"lab-home"},
			"labels":     map[string]any{"lab.example/owner-id": user.UserID},
			"parameters": map[string]any{"allow-recurring-job-while-volume-detached": "true"}}}
	if _, err := c.Client.ApplyObject(ctx, "lab-runtime", longhornRecurringJobResource, c.longhornNamespace(), name, job); err != nil {
		return fmt.Errorf("apply home recurring job: %w", err)
	}
	return nil
}

func (c *Controller) longhornNamespace() string {
	if c.LonghornNamespace != "" {
		return c.LonghornNamespace
	}
	return "longhorn-system"
}
