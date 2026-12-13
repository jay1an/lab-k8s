package controller

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"strings"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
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
	bindingSum := sha256.Sum256([]byte(pvcUID))
	group := "lab-home-" + plainUUID(user.UserID) + "-" + hex.EncodeToString(bindingSum[:4])
	groupLabel := "recurring-job-group.longhorn.io/" + group
	volumeLabels := cloneMap(nestedMap(volumeMeta, "labels"))
	if stringValue(volumeLabels[groupLabel]) != "enabled" {
		volumeLabels[groupLabel] = "enabled"
		volumePatch := labelPatch(volumeMeta, groupLabel)
		if _, err := c.Client.PatchObject(ctx, longhornVolumeResource, namespace, volumeName, volumePatch); err != nil {
			return fmt.Errorf("label owner Longhorn volume: %w", err)
		}
	}
	// Longhorn may select the PVC directly when the source label is enabled.
	pvcLabelsCopy := cloneMap(pvcLabels)
	if stringValue(pvcLabels["recurring-job.longhorn.io/source"]) == "enabled" {
		pvcLabelsCopy[groupLabel] = "enabled"
		pvcPatch := labelPatch(pvcMeta, groupLabel)
		if _, err := c.Client.PatchObject(ctx, project.PVClaimResource, user.Namespace, claim, pvcPatch); err != nil {
			return fmt.Errorf("label owner Home PVC for recurring backup: %w", err)
		}
	}
	name := "lab-home-" + plainUUID(user.UserID)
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

// labelPatch is a narrow merge patch: only UID/resourceVersion and the one
// new group label are submitted. Existing labels are merged by the API; spec,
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

func cloneMap(in map[string]any) map[string]any {
	out := make(map[string]any, len(in))
	for k, v := range in {
		out[k] = v
	}
	return out
}

func shallowCopy(in map[string]any) map[string]any {
	out := make(map[string]any, len(in))
	for k, v := range in {
		out[k] = v
	}
	return out
}

func (c *Controller) longhornNamespace() string {
	if c.LonghornNamespace != "" {
		return c.LonghornNamespace
	}
	return "longhorn-system"
}
