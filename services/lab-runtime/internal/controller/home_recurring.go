package controller

import (
	"context"
	"fmt"
	"strings"

	"lab.example.org/lab-runtime/internal/homebackup"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

var longhornVolumeResource = kube.GroupVersion("longhorn.io", "v1beta2", "volumes")
var longhornRecurringJobResource = kube.GroupVersion("longhorn.io", "v1beta2", "recurringjobs")

func personalScheduleEnabled(u policy.User) bool {
	return u.Home.BackupEnabled && u.Home.BackupFrequency != "" && u.Home.BackupFrequency != "manual"
}

// A complete, current list can only prove absence for this pass. Never use
// a list entry as permission to remove a job. The named GET still checks
// ownership and supplies the UID precondition. No extra read for one user.
func (c *Controller) syncHomeSchedules(ctx context.Context, users []policy.User, pass *projectionPass) []error {
	ns := c.longhornNamespace()
	var jobs map[kube.NamespacedName]kube.ObjectVersion
	disabled := 0
	for _, user := range users {
		if !personalScheduleEnabled(user) {
			disabled++
		}
	}
	if disabled > 1 {
		jobs = listForPass(ctx, pass, longhornRecurringJobResource, func(ctx context.Context) (map[kube.NamespacedName]kube.ObjectVersion, error) {
			return c.Client.ListNamespaceVersions(ctx, longhornRecurringJobResource, ns)
		})
	}
	var errs []error
	for _, user := range users {
		var err error
		if jobs != nil && !personalScheduleEnabled(user) {
			key := kube.NamespacedName{Namespace: ns, Name: homebackup.JobNameForOwner(user.UserID)}
			version, found := jobs[key]
			if !found || !version.Valid() {
				continue // absent or already being deleted
			}
			err = c.removePersonalSchedule(ctx, user.UserID, version.UID)
		} else {
			err = c.syncHomeRecurringJob(ctx, user)
		}
		if err != nil {
			errs = append(errs, fmt.Errorf("user %s backup settings: %w", user.UserID, err))
		}
	}
	return errs
}

// syncHomeRecurringJob maps the user's automatic backup setting to one standard
// Longhorn RecurringJob. Disabling removes only the schedule, never backups.
func (c *Controller) syncHomeRecurringJob(ctx context.Context, user policy.User) error {
	if !personalScheduleEnabled(user) {
		return c.removePersonalSchedule(ctx, user.UserID, "")
	}
	cron := map[string]string{"hourly": "0 * * * *", "daily": "0 0 * * *", "weekly": "0 0 * * 0"}[user.Home.BackupFrequency]
	if cron == "" {
		return fmt.Errorf("unsupported Home backup frequency %q", user.Home.BackupFrequency)
	}
	claim := user.Home.Claim
	if claim == "" {
		claim = policy.HomeClaimFor(user.UserID)
	}
	namespace := c.longhornNamespace()
	pvc, ok, err := c.Client.GetObject(ctx, project.PVClaimResource, user.Namespace, claim)
	if err != nil || !ok {
		return fmt.Errorf("home recurring job: current PVC is not readable: %w", err)
	}
	pvcMeta := nestedMap(pvc, "metadata")
	pvcLabels := nestedMap(pvcMeta, "labels")
	if stringValue(pvcLabels[project.OwnerIDLabel]) != user.UserID {
		return fmt.Errorf("home recurring job: PVC owner does not match %s", user.UserID)
	}
	pvcUID := stringValue(pvcMeta["uid"])
	pvName := stringValue(nestedMap(pvc, "spec")["volumeName"])
	if pvcUID == "" || pvName == "" || stringValue(nestedMap(pvc, "status")["phase"]) != "Bound" {
		return fmt.Errorf("home recurring job: current Home PVC is not bound")
	}
	pv, ok, err := c.Client.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil || !ok {
		return fmt.Errorf("home recurring job: current PV is not readable: %w", err)
	}
	claimRef := nestedMap(nestedMap(pv, "spec"), "claimRef")
	if stringValue(claimRef["uid"]) != pvcUID || stringValue(claimRef["name"]) != claim {
		return fmt.Errorf("home recurring job: PV claimRef does not match the current PVC")
	}
	csi := nestedMap(nestedMap(pv, "spec"), "csi")
	handle := stringValue(csi["volumeHandle"])
	if stringValue(csi["driver"]) != "driver.longhorn.io" || handle == "" {
		return fmt.Errorf("home recurring job: PV is not a Longhorn CSI volume")
	}
	volume, err := c.findHomeLonghornVolume(ctx, namespace, user.Namespace, claim, pvName, handle)
	if err != nil {
		return err
	}
	volumeMeta := nestedMap(volume, "metadata")
	volumeName := stringValue(volumeMeta["name"])
	if volumeName == "" {
		return fmt.Errorf("home recurring job: Longhorn volume has no name")
	}
	if owner := stringValue(nestedMap(volumeMeta, "labels")[project.OwnerIDLabel]); owner != "" && owner != user.UserID {
		return fmt.Errorf("home recurring job: Longhorn volume owner does not match")
	}
	// The group name includes an immutable binding identifier (PVC UID), so a
	// retained old volume keeps its old group and cannot be selected after a
	// PVC/PV rebind. The RecurringJob name stays stable per owner.
	group := homebackup.GroupName(user.UserID, pvcUID)
	if err := c.selectHomeSchedule(ctx, user.Namespace, claim, pvcMeta, volumeMeta, group); err != nil {
		return err
	}
	name := homebackup.JobNameForOwner(user.UserID)
	job := map[string]any{"apiVersion": "longhorn.io/v1beta2", "kind": "RecurringJob",
		"metadata": map[string]any{"name": name, "namespace": namespace,
			"labels": map[string]any{"lab.example/owner-id": user.UserID, "lab.example/home-backup": "true"}},
		"spec": map[string]any{"name": name, "task": "backup", "cron": cron, "retain": 84,
			"concurrency": 1, "groups": []any{group},
			"labels":     map[string]any{"lab.example/owner-id": user.UserID},
			"parameters": map[string]any{"allow-recurring-job-while-volume-detached": "true"}}}
	if _, err := c.Client.ApplyObject(ctx, "lab-runtime", longhornRecurringJobResource, namespace, name, job); err != nil {
		return fmt.Errorf("apply home recurring job: %w", err)
	}
	return nil
}

// findHomeLonghornVolume resolves the Longhorn volume for a PV handle. Longhorn
// shortens CR names for long PVC/volume names, so an exact miss falls back to
// a unique prefix match; ambiguous matches are rejected.
func (c *Controller) findHomeLonghornVolume(ctx context.Context, namespace, namespaceUser, claim, pvName, handle string) (map[string]any, error) {
	volume, ok, err := c.Client.GetObject(ctx, longhornVolumeResource, namespace, handle)
	if err != nil {
		return nil, fmt.Errorf("read Longhorn volume %q: %w", handle, err)
	}
	if ok && stringValue(nestedMap(volume, "metadata")["name"]) == handle {
		binding := nestedMap(nestedMap(volume, "status"), "kubernetesStatus")
		if binding["namespace"] == nil || (stringValue(binding["namespace"]) == namespaceUser && stringValue(binding["pvcName"]) == claim && stringValue(binding["pvName"]) == pvName) {
			return volume, nil
		}
		return nil, fmt.Errorf("Longhorn volume status is bound to another PVC/PV")
	}
	volumes, err := c.Client.ListObjects(ctx, longhornVolumeResource, namespace, "")
	if err != nil {
		return nil, fmt.Errorf("list Longhorn volumes: %w", err)
	}
	var matches []map[string]any
	for _, candidate := range volumes {
		name := stringValue(nestedMap(candidate, "metadata")["name"])
		if name == "" || !strings.HasPrefix(handle, name) || len(name) < 8 {
			continue
		}
		binding := nestedMap(nestedMap(candidate, "status"), "kubernetesStatus")
		if stringValue(binding["namespace"]) != namespaceUser || stringValue(binding["pvcName"]) != claim || stringValue(binding["pvName"]) != pvName {
			continue
		}
		matches = append(matches, candidate)
	}
	if len(matches) != 1 {
		return nil, fmt.Errorf("Longhorn volume for handle %q is missing or ambiguous (%d matches)", handle, len(matches))
	}
	return matches[0], nil
}

// labelPatch is a narrow merge patch on UID/resourceVersion and selection
// labels only. Existing labels are merged by the API. Spec,
// status, managedFields and unrelated labels are never owned or replaced.
func labelPatch(meta map[string]any, groupLabel string) map[string]any {
	m := map[string]any{"labels": map[string]any{groupLabel: "enabled"}}
	for _, key := range []string{"uid", "resourceVersion"} {
		if value := stringValue(meta[key]); value != "" {
			m[key] = value
		}
	}
	return map[string]any{"metadata": m}
}

// removePersonalSchedule never issues a delete for an absent, unrelated or
// replaced schedule. In particular, it never changes the shared daily job.
func (c *Controller) removePersonalSchedule(ctx context.Context, owner, listedUID string) error {
	name := homebackup.JobNameForOwner(owner)
	ns := c.longhornNamespace()
	obj, found, err := c.Client.GetObject(ctx, longhornRecurringJobResource, ns, name)
	if err != nil || !found {
		return err
	}
	meta := nestedMap(obj, "metadata")
	labels := nestedMap(meta, "labels")
	uid := stringValue(meta["uid"])
	if uid == "" || labels[project.OwnerIDLabel] != owner || labels["lab.example/home-backup"] != "true" {
		return fmt.Errorf("unrecognized personal backup schedule")
	}
	if listedUID != "" && listedUID != uid {
		return fmt.Errorf("personal backup schedule replaced during reconciliation")
	}
	return c.Client.DeleteOwnedObject(ctx, longhornRecurringJobResource, ns, name, uid)
}

// selectHomeSchedule updates only the authoritative side. Longhorn copies
// selections from a source PVC, so patching the volume as well can race with
// its controller and requires privileges the lab Runtime does not have.
func (c *Controller) selectHomeSchedule(ctx context.Context, ns, claim string, pvc, volume map[string]any, group string) error {
	key := "recurring-job-group.longhorn.io/" + group
	labels := nestedMap(pvc, "labels")
	selected := nestedMap(volume, "labels")
	if labels[project.RecurringSource] == "enabled" {
		if labels[key] == "enabled" {
			return nil
		}
		_, err := c.Client.PatchObject(ctx, project.PVClaimResource, ns, claim, labelPatch(pvc, key))
		return err
	}
	if selected[key] == "enabled" {
		return nil
	}
	if selected[project.HomeDailyLabel] == "enabled" {
		// Older lab Homes have their daily selection on the volume. Only
		// move it to the PVC if the owner opts in to an extra schedule,
		// preserving every existing selection. Never guess custom rules.
		patch := labelPatch(pvc, key)
		add := nestedMap(nestedMap(patch, "metadata"), "labels")
		add[project.RecurringSource] = "enabled"
		for _, source := range []map[string]any{labels, selected} {
			for k, v := range source {
				if !strings.HasPrefix(k, "recurring-job.longhorn.io/") && !strings.HasPrefix(k, "recurring-job-group.longhorn.io/") {
					continue
				}
				if (k != project.HomeDailyLabel && k != "recurring-job-group.longhorn.io/default" && k != key) || v != "enabled" {
					return fmt.Errorf("unexpected existing Home backup selection")
				}
				add[k] = "enabled"
			}
		}
		_, err := c.Client.PatchObject(ctx, project.PVClaimResource, ns, claim, patch)
		return err
	}
	// Compatibility with deployments managing selections on volumes directly.
	_, err := c.Client.PatchObject(ctx, longhornVolumeResource, c.longhornNamespace(),
		stringValue(volume["name"]), labelPatch(volume, key))
	return err
}

func (c *Controller) longhornNamespace() string {
	if c.LonghornNamespace != "" {
		return c.LonghornNamespace
	}
	return "longhorn-system"
}
