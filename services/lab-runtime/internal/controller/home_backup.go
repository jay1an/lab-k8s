package controller

import (
	"context"
	"errors"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

var (
	longhornSnapshotResource = kube.GroupVersion("longhorn.io", "v1beta2", "snapshots")
	longhornBackupResource   = kube.GroupVersion("longhorn.io", "v1beta2", "backups")
	longhornVolumeResource   = kube.GroupVersion("longhorn.io", "v1beta2", "volumes")
)

// processHomeBackupTask claims one standard Longhorn backup job, creates the
// Snapshot/Backup CRs idempotently, observes their status and reports only the
// confirmed result. It does not run a second backup engine.
func (c *Controller) processHomeBackupTask(ctx context.Context, state policy.DesiredState) error {
	if c.StoragePolicy == nil || c.WorkerID == "" {
		return nil
	}
	task := c.pendingBackup
	if task == nil {
		claimed, err := c.StoragePolicy.ClaimHomeBackupTask(ctx, c.WorkerID)
		if err != nil {
			return fmt.Errorf("claim home backup: %w", err)
		}
		if claimed == nil {
			return nil
		}
		c.pendingBackup = claimed
		task = claimed
	}
	finish := func() { c.pendingBackup = nil }
	namespace := c.LonghornNamespace
	if namespace == "" {
		namespace = "longhorn-system"
	}
	fail := func(code, message string, retry bool) error {
		return c.reportBackup(ctx, task, map[string]any{
			"owner_id": task.OwnerID, "attempt": task.Attempt, "lease_id": task.LeaseID,
			"worker_id": task.WorkerID, "status": "FAILED", "error_code": code,
			"error_message": message, "retryable": retry,
		}, finish)
	}
	var user *policy.User
	for i := range state.Users {
		if state.Users[i].UserID == task.OwnerID {
			user = &state.Users[i]
			break
		}
	}
	if user == nil {
		return fail("owner_missing", "owner is not in the desired state", true)
	}
	claim := task.Claim
	if claim == "" {
		claim = claimFor(task.OwnerID)
	}
	pvc, ok, err := c.Client.GetObject(ctx, project.PVClaimResource, user.Namespace, claim)
	if err != nil {
		return fmt.Errorf("read home claim for backup: %w", err)
	}
	if !ok {
		return nil
	}
	meta := nestedMap(pvc, "metadata")
	if owner, _ := nestedMap(meta, "labels")[project.OwnerIDLabel].(string); owner != task.OwnerID {
		return fail("owner_mismatch", "claim owner does not match the backup task", true)
	}
	pvcUID := stringValue(meta["uid"])
	volumeName := stringValue(nestedMap(pvc, "spec")["volumeName"])
	if volumeName == "" || pvcUID == "" {
		return fail("claim_not_bound", "claim has no bound volume", true)
	}
	if phase := stringValue(nestedMap(pvc, "status")["phase"]); phase != "Bound" {
		return nil
	}
	pv, ok, err := c.Client.GetObject(ctx, project.PVResource, "", volumeName)
	if err != nil || !ok {
		return nil
	}
	handle := stringValue(nestedMap(nestedMap(pv, "spec"), "csi")["volumeHandle"])
	if handle == "" {
		return fail("volume_handle_missing", "PV csi.volumeHandle is missing", true)
	}
	if _, ok, err := c.Client.GetObject(ctx, longhornVolumeResource, namespace, handle); err != nil || !ok {
		return nil // volume CR not visible yet
	}
	snapshotName := "home-snap-" + task.BackupID
	backupName := "home-backup-" + task.BackupID
	labels := map[string]any{"lab.example/owner-id": task.OwnerID, "lab.example/backup-id": task.BackupID}
	snapshot := map[string]any{"apiVersion": "longhorn.io/v1beta2", "kind": "Snapshot",
		"metadata": map[string]any{"name": snapshotName, "namespace": namespace, "labels": labels},
		"spec":     map[string]any{"volume": handle, "createSnapshot": true, "labels": labels}}
	if _, err := c.Client.ApplyObject(ctx, "lab-runtime", longhornSnapshotResource, namespace, snapshotName, snapshot); err != nil {
		return fmt.Errorf("apply longhorn snapshot: %w", err)
	}
	snap, ok, err := c.Client.GetObject(ctx, longhornSnapshotResource, namespace, snapshotName)
	if err != nil || !ok {
		return nil
	}
	snapStatus := nestedMap(snap, "status")
	if ready, _ := snapStatus["readyToUse"].(bool); !ready {
		return nil
	}
	creation := stringValue(snapStatus["creationTime"])
	if creation == "" {
		return nil
	}
	sourceTime, err := time.Parse(time.RFC3339, creation)
	if err != nil {
		return nil
	}
	backup := map[string]any{"apiVersion": "longhorn.io/v1beta2", "kind": "Backup",
		"metadata": map[string]any{"name": backupName, "namespace": namespace, "labels": labels},
		"spec": map[string]any{"snapshotName": snapshotName, "backupMode": "incremental",
			"labels": map[string]any{"lab.example/backup-id": task.BackupID}}}
	if _, err := c.Client.ApplyObject(ctx, "lab-runtime", longhornBackupResource, namespace, backupName, backup); err != nil {
		return fmt.Errorf("apply longhorn backup: %w", err)
	}
	observed, ok, err := c.Client.GetObject(ctx, longhornBackupResource, namespace, backupName)
	if err != nil || !ok {
		return nil
	}
	status := nestedMap(observed, "status")
	if message := stringValue(status["error"]); message != "" {
		return fail("backup_failed", message, true)
	}
	lastSynced := stringValue(status["lastSyncedAt"])
	backupCreated := stringValue(status["backupCreatedAt"])
	progress := 0
	if value, ok := status["progress"].(float64); ok {
		progress = int(value)
	}
	if lastSynced == "" || progress < 100 || backupCreated == "" {
		return nil
	}
	completedAt, err := time.Parse(time.RFC3339, backupCreated)
	if err != nil {
		return nil
	}
	if err := c.reportBackup(ctx, task, map[string]any{
		"owner_id": task.OwnerID, "attempt": task.Attempt, "lease_id": task.LeaseID,
		"worker_id": task.WorkerID, "status": "READY", "generation": "longhorn/" + backupName,
		"consistency_mode": "snapshot", "source_snapshot_at": sourceTime, "completed_at": completedAt,
		"files": 0, "bytes": 0,
	}, finish); err != nil {
		return err
	}
	return nil
}

// reportBackup clears the retained task only on success or a stale-lease 409.
// The next reconcile claims a fresh attempt/lease and reuses the same
// backup-id/Snapshot/Backup; a stale executor is never allowed to report.
func (c *Controller) reportBackup(ctx context.Context, task *policy.HomeBackupTask, body map[string]any, finish func()) error {
	err := c.StoragePolicy.ReportHomeBackup(ctx, task.BackupID, body)
	if err == nil {
		finish()
		return nil
	}
	var httpErr *policy.Error
	if errors.As(err, &httpErr) && (httpErr.Status == 409 || httpErr.Status == 410) {
		finish()
		return nil
	}
	return err
}
