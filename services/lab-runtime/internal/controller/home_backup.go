package controller

import (
	"context"
	"errors"
	"fmt"
	"net/http"

	"lab.example.org/lab-runtime/internal/homebackup"
	"lab.example.org/lab-runtime/internal/policy"
)

// A manual backup keeps a lease only while it can advance. At expiry,
// return to the queue even if Longhorn has not finished. A later attempt
// uses the same backup ID and can resume the existing snapshot.
func (c *Controller) processHomeBackupTask(ctx context.Context, state policy.DesiredState) error {
	if c.StoragePolicy == nil || c.WorkerID == "" {
		return nil
	}
	if task := c.pendingBackup; task != nil && (task.LeasedUntil == nil || !c.now().Before(*task.LeasedUntil)) {
		c.pendingBackup = nil
	}
	if c.pendingBackup == nil {
		task, err := c.StoragePolicy.ClaimHomeBackupTask(ctx, c.WorkerID)
		if err != nil {
			return fmt.Errorf("claim home backup: %w", err)
		}
		if task == nil {
			return nil
		}
		if task.LeasedUntil == nil || !c.now().Before(*task.LeasedUntil) || task.Attempt < 1 ||
			task.BackupID == "" || task.LeaseID == "" || task.WorkerID != c.WorkerID || task.OwnerID == "" {
			return fmt.Errorf("invalid or expired Home backup assignment")
		}
		c.pendingBackup = task
	}
	task := *c.pendingBackup
	ctx, cancel := context.WithTimeout(ctx, task.LeasedUntil.Sub(c.now()))
	defer cancel()

	result, err := c.advanceBackup(ctx, state, task)
	if err != nil {
		return fmt.Errorf("observe manual Home backup: %w", err)
	}
	if result.Generation == "" && result.Failure == "" {
		return nil
	}
	if !c.now().Before(*task.LeasedUntil) {
		c.pendingBackup = nil
		return nil
	}
	report := policy.HomeBackupReport{
		OwnerID: task.OwnerID, Attempt: task.Attempt, LeaseID: task.LeaseID, WorkerID: task.WorkerID,
		Status: "FAILED", ErrorCode: result.Failure,
	}
	if result.Failure == "" {
		report.Status = "READY"
		report.Generation = result.Generation
		report.ConsistencyMode = "snapshot"
		report.SourceSnapshotAt = &result.SnapshotAt
		report.CompletedAt = &result.CompletedAt
	}
	err = c.StoragePolicy.ReportHomeBackup(ctx, task.BackupID, report)
	var httpErr *policy.Error
	if err == nil || (errors.As(err, &httpErr) && (httpErr.Status == http.StatusConflict || httpErr.Status == http.StatusGone)) {
		c.pendingBackup = nil
		return nil
	}
	return fmt.Errorf("report Home backup: %w", err)
}

func (c *Controller) advanceBackup(ctx context.Context, state policy.DesiredState, task policy.HomeBackupTask) (homebackup.ManualResult, error) {
	for _, user := range state.Users {
		if user.UserID != task.OwnerID {
			continue
		}
		// The snapshot may predate a change of Home. Never take a
		// snapshot of a replacement volume under the prior assignment.
		if user.Home.Claim != task.Claim || user.Home.Volume != task.Volume ||
			task.Volume == "" || task.Claim != policy.HomeClaimFor(task.OwnerID) {
			return homebackup.ManualResult{Failure: "home_binding_changed"}, nil
		}
		return homebackup.AdvanceManual(ctx, c.Client, c.longhornNamespace(), task)
	}
	// The worker may have fetched this roster just before enrollment.
	// Wait for the next complete snapshot while the lease is valid.
	return homebackup.ManualResult{}, nil
}
