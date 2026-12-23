package controller

import (
	"context"
	"errors"
	"fmt"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// processHomeTask claims one Longhorn Home task and reports only observed
// evidence. A nil task is normal; transient not-bound/identity-missing states
// stay pending (no READY, no FAILED) so the lease can expire and retry.
func (c *Controller) processHomeTask(ctx context.Context, state policy.DesiredState) error {
	if c.StoragePolicy == nil || c.WorkerID == "" {
		return nil
	}
	task := c.pendingHomeTask
	now := c.now()
	if task != nil && task.LeasedUntil != nil && !now.Before(*task.LeasedUntil) {
		// The previous lease is dead; clear it before claiming a fresh attempt.
		c.pendingHomeTask = nil
		task = nil
	}
	if task == nil {
		claimed, err := c.StoragePolicy.ClaimHomeTask(ctx, c.WorkerID)
		if err != nil {
			return fmt.Errorf("claim home task: %w", err)
		}
		if claimed == nil {
			return nil
		}
		c.pendingHomeTask = claimed
		task = claimed
	}
	report := policy.HomeTaskReport{
		TaskID: task.TaskID, CoderUserID: task.CoderUserID, Namespace: task.Namespace,
		Attempt: task.Attempt, LeaseID: task.LeaseID, WorkerID: task.WorkerID,
		LeasedUntil: task.LeasedUntil, Status: "FAILED", Claim: claimFor(task.CoderUserID),
		BackendKind: "longhorn",
	}
	var user *policy.User
	for i := range state.Users {
		if state.Users[i].UserID == task.CoderUserID {
			user = &state.Users[i]
			break
		}
	}
	if user == nil {
		report.ErrorCode, report.ErrorMessage = "owner_missing", "the owner is not in the desired state"
		return c.reportHomeTask(ctx, report)
	}
	if !c.managesUser(*user) || user.Status == "suspended" || (task.Namespace != "" && task.Namespace != user.Namespace) {
		report.ErrorCode, report.ErrorMessage, report.Retryable = "owner_inactive", "home owner is not active in this controller", true
		return c.reportHomeTask(ctx, report)
	}
	uid, gid := int64(0), int64(0)
	if user.Home.UID != nil {
		uid = *user.Home.UID
	}
	if user.Home.GID != nil {
		gid = *user.Home.GID
	}
	report.UID, report.GID = &uid, &gid
	report.Enforce = "longhorn"
	namespace := task.Namespace
	if namespace == "" {
		namespace = desired.Namespace(task.CoderUserID)
	}
	pvc, ok, err := c.Client.GetObject(ctx, project.PVClaimResource, namespace, report.Claim)
	if err != nil {
		return fmt.Errorf("read home claim: %w", err)
	}
	if !ok {
		return nil // created by the namespace projection; wait for the next scan
	}
	meta := nestedMap(pvc, "metadata")
	labels := nestedMap(meta, "labels")
	owner, _ := labels[project.OwnerIDLabel].(string)
	pvcUID, _ := meta["uid"].(string)
	spec := nestedMap(pvc, "spec")
	status := nestedMap(pvc, "status")
	phase, _ := status["phase"].(string)
	capacity := quantityBytes(stringValue(nestedMap(status, "capacity")["storage"]))
	class, _ := spec["storageClassName"].(string)
	volume, _ := spec["volumeName"].(string)
	access := stringSlice(spec["accessModes"])
	ready := true
	reason := ""
	switch {
	case owner != task.CoderUserID:
		ready, reason = false, "pvc owner does not match the task"
	case pvcUID == "":
		ready, reason = false, "pvc has no instance uid"
	case class != "lab-home-longhorn":
		ready, reason = false, "pvc storage class is not lab-home-longhorn"
	case !contains(access, "ReadWriteMany"):
		ready, reason = false, "pvc is not RWX"
	case phase != "Bound":
		ready, reason = false, "pvc is not Bound yet"
	case volume == "":
		ready, reason = false, "pvc has no volume"
	case capacity < task.QuotaBytes:
		ready, reason = false, "capacity_wait"
	case uid <= 0 || gid <= 0:
		ready, reason = false, "registered Home uid/gid is missing"
	}
	if !ready {
		if reason == "pvc is not Bound yet" || reason == "capacity_wait" {
			return nil // pending; do not produce a false READY/FAILED
		}
		report.ErrorCode, report.ErrorMessage, report.Retryable = "home_not_ready", reason, true
		return c.reportHomeTask(ctx, report)
	}
	pvName := volume
	pv, ok, err := c.Client.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil {
		return fmt.Errorf("read home pv: %w", err)
	}
	if !ok {
		return nil
	}
	pvSpec := nestedMap(pv, "spec")
	csi := nestedMap(pvSpec, "csi")
	driver, _ := csi["driver"].(string)
	claimRef := nestedMap(pvSpec, "claimRef")
	claimRefUID, _ := claimRef["uid"].(string)
	pvCapacity := quantityBytes(stringValue(nestedMap(pvSpec, "capacity")["storage"]))
	if driver != "driver.longhorn.io" || claimRefUID != pvcUID || pvCapacity < task.QuotaBytes {
		report.ErrorCode, report.ErrorMessage, report.Retryable = "csi_evidence_mismatch", "PV driver/claimRef/capacity does not match the task", true
		return c.reportHomeTask(ctx, report)
	}
	if !user.Home.Initialized {
		initialized, err := c.ensureHomeInit(ctx, task, report.Claim, pvcUID, namespace, uid, gid)
		if err != nil {
			return err
		}
		if !initialized {
			return nil
		}
	}
	readyTrue := true
	namespaceReady := true
	limit := task.QuotaBytes
	report.Status = "READY"
	report.HomeReady, report.NamespaceReady = &readyTrue, &namespaceReady
	report.HardLimitBytes = &limit
	report.UsedBytes = nil
	report.Volume = pvName
	report.Longhorn = &policy.LonghornHomeEvidence{StorageClass: class, CSIDriver: driver,
		PVCUID: pvcUID, PVName: pvName, AccessMode: "RWX", Bound: true,
		CapacityBytes: capacity, Filesystem: "ext4"}
	return c.reportHomeTask(ctx, report)
}

func (c *Controller) reportHomeTask(ctx context.Context, report policy.HomeTaskReport) error {
	if c.StoragePolicy == nil {
		return nil
	}
	err := c.StoragePolicy.ReportHomeTask(ctx, report)
	if err == nil {
		c.clearHomeTask(report.TaskID)
		return nil
	}
	var httpErr *policy.Error
	if errors.As(err, &httpErr) && (httpErr.Status == 409 || httpErr.Status == 410) {
		c.clearHomeTask(report.TaskID)
		return nil
	}
	return fmt.Errorf("report home task %s: %w", report.TaskID, err)
}

func (c *Controller) clearHomeTask(taskID string) {
	if c.pendingHomeTask != nil && c.pendingHomeTask.TaskID == taskID {
		c.pendingHomeTask = nil
	}
}

func claimFor(userID string) string {
	plain := ""
	for _, r := range userID {
		if r != '-' {
			plain += string(r)
		}
	}
	return "home-" + plain
}

func stringSlice(value any) []string {
	items, _ := value.([]any)
	out := make([]string, 0, len(items))
	for _, item := range items {
		if text, ok := item.(string); ok {
			out = append(out, text)
		}
	}
	return out
}

func contains(items []string, want string) bool {
	for _, item := range items {
		if item == want {
			return true
		}
	}
	return false
}
