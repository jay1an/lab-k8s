package policy

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"time"
)

// SSDBindingEvidence describes the observed PV and PVC for one SSD space.
type SSDBindingEvidence struct {
	SpaceID           string `json:"space_id,omitempty"`
	PV                string `json:"pv,omitempty"`
	Claim             string `json:"claim,omitempty"`
	PVUID             string `json:"pv_uid,omitempty"`
	PVCUID            string `json:"pvc_uid,omitempty"`
	ClaimRefName      string `json:"claim_ref_name,omitempty"`
	ClaimRefNamespace string `json:"claim_ref_namespace,omitempty"`
	ClaimRefUID       string `json:"claim_ref_uid,omitempty"`
	Server            string `json:"server,omitempty"`
	Share             string `json:"share,omitempty"`
	CapacityBytes     int64  `json:"capacity_bytes,omitempty"`
	Bound             bool   `json:"bound,omitempty"`
}

func (c *Client) ReportSSDBinding(ctx context.Context, spaceID, ownerID string, revision int64, ready bool, evidence SSDBindingEvidence) error {
	body, err := json.Marshal(map[string]any{
		"owner_id": ownerID, "revision": revision, "ready": ready, "evidence": evidence,
	})
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/runtime/ssd/spaces/"+url.PathEscape(spaceID)+"/binding-status", body, nil)
	return err
}

// HomeTask is one Longhorn Home provision/resize task from the storage queue.
type HomeTask struct {
	TaskID      string     `json:"task_id"`
	CoderUserID string     `json:"coder_user_id"`
	Username    string     `json:"username"`
	Namespace   string     `json:"namespace"`
	QuotaBytes  int64      `json:"quota_bytes"`
	Operation   string     `json:"operation"`
	Attempt     int        `json:"attempt"`
	LeaseID     string     `json:"lease_id"`
	WorkerID    string     `json:"worker_id"`
	LeasedUntil *time.Time `json:"leased_until"`
}

// LonghornHomeEvidence is the observed CSI/PVC result reported to Policy.
type LonghornHomeEvidence struct {
	StorageClass  string `json:"storage_class"`
	CSIDriver     string `json:"csi_driver"`
	PVCUID        string `json:"pvc_uid"`
	PVName        string `json:"pv_name"`
	AccessMode    string `json:"access_mode"`
	Bound         bool   `json:"bound"`
	CapacityBytes int64  `json:"capacity_bytes"`
	Filesystem    string `json:"filesystem"`
}

// HomeTaskReport is the fenced READY/FAILED report for a Home task.
type HomeTaskReport struct {
	TaskID         string                `json:"task_id"`
	CoderUserID    string                `json:"coder_user_id"`
	Namespace      string                `json:"namespace"`
	Attempt        int                   `json:"attempt"`
	LeaseID        string                `json:"lease_id"`
	WorkerID       string                `json:"worker_id"`
	LeasedUntil    *time.Time            `json:"leased_until,omitempty"`
	Status         string                `json:"status"`
	Claim          string                `json:"claim"`
	Volume         string                `json:"volume"`
	UID            *int64                `json:"uid"`
	GID            *int64                `json:"gid"`
	ProjectID      *int64                `json:"project_id"`
	HardLimitBytes *int64                `json:"hard_limit_bytes"`
	UsedBytes      *int64                `json:"used_bytes"`
	Enforce        string                `json:"enforce"`
	NamespaceReady *bool                 `json:"namespace_ready"`
	HomeReady      *bool                 `json:"home_ready"`
	BackendKind    string                `json:"backend_kind"`
	Longhorn       *LonghornHomeEvidence `json:"longhorn,omitempty"`
	ErrorCode      string                `json:"error_code,omitempty"`
	ErrorMessage   string                `json:"error_message,omitempty"`
	Retryable      bool                  `json:"retryable,omitempty"`
}

// Both queues explicitly encode an idle worker as {"task":null}. A
// missing field means we have no evidence about the outcome of this claim.
func claimTask[T any](ctx context.Context, c *Client, path, workerID string) (*T, error) {
	body, err := json.Marshal(map[string]string{"worker_id": workerID, "backend_kind": "longhorn"})
	if err != nil {
		return nil, err
	}
	var out struct {
		Task json.RawMessage `json:"task"`
	}
	if _, err := c.do(ctx, http.MethodPost, path, body, &out); err != nil {
		return nil, err
	}
	var task *T
	if err := json.Unmarshal(out.Task, &task); err != nil {
		return nil, fmt.Errorf("decode storage task: %w", err)
	}
	return task, nil
}

// ClaimHomeTask claims one Longhorn provision or resize task.
func (c *Client) ClaimHomeTask(ctx context.Context, workerID string) (*HomeTask, error) {
	return claimTask[HomeTask](ctx, c, "/internal/v1/storage/tasks/claim", workerID)
}

// ReportHomeTask sends the fenced READY/FAILED result.
func (c *Client) ReportHomeTask(ctx context.Context, report HomeTaskReport) error {
	body, err := json.Marshal(report)
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/storage/tasks/"+url.PathEscape(report.TaskID)+"/report", body, nil)
	return err
}

// HomeBackupTask is one manual/standard Longhorn Home backup job.
type HomeBackupTask struct {
	BackupID         string     `json:"backup_id"`
	OwnerID          string     `json:"owner_id"`
	Claim            string     `json:"claim"`
	Volume           string     `json:"volume"`
	Attempt          int        `json:"attempt"`
	LeaseID          string     `json:"lease_id"`
	WorkerID         string     `json:"worker_id"`
	LeasedUntil      *time.Time `json:"leased_until"`
	Status           string     `json:"status,omitempty"`
	Trigger          string     `json:"trigger,omitempty"`
	Generation       string     `json:"generation,omitempty"`
	ConsistencyMode  string     `json:"consistency_mode,omitempty"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at,omitempty"`
	CompletedAt      *time.Time `json:"completed_at,omitempty"`
}

// ClaimHomeBackupTask claims one backup task from the storage queue.
func (c *Client) ClaimHomeBackupTask(ctx context.Context, workerID string) (*HomeBackupTask, error) {
	return claimTask[HomeBackupTask](ctx, c, "/internal/v1/storage/home/backups/claim", workerID)
}

// HomeBackupReport ties a single immutable outcome to its queue assignment.
type HomeBackupReport struct {
	OwnerID          string     `json:"owner_id"`
	Attempt          int        `json:"attempt"`
	LeaseID          string     `json:"lease_id"`
	WorkerID         string     `json:"worker_id"`
	Status           string     `json:"status"`
	Generation       string     `json:"generation,omitempty"`
	ConsistencyMode  string     `json:"consistency_mode,omitempty"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at,omitempty"`
	CompletedAt      *time.Time `json:"completed_at,omitempty"`
	ErrorCode        string     `json:"error_code,omitempty"`
}

func (c *Client) ReportHomeBackup(ctx context.Context, backupID string, body HomeBackupReport) error {
	raw, err := json.Marshal(body)
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/storage/home/backups/"+url.PathEscape(backupID)+"/report", raw, nil)
	return err
}

// InitHomeTask records the observed Home initialization evidence under the
// Home task lease. It never sets initialized without a real pvc_uid/uid/gid.
func (c *Client) InitHomeTask(ctx context.Context, taskID string, body map[string]any) error {
	raw, err := json.Marshal(body)
	if err != nil {
		return err
	}
	_, err = c.do(ctx, http.MethodPost,
		"/internal/v1/storage/tasks/"+url.PathEscape(taskID)+"/init", raw, nil)
	return err
}
