package model

import (
	"github.com/google/uuid"
	"time"
)

// StorageTask is one home provisioning job handed to W1.
//
// Every claim carries a fresh LeaseID and the WorkerID that took it; a report
// is only accepted from the same attempt/lease/worker while the lease is live.
type StorageTask struct {
	TaskID      uuid.UUID  `json:"task_id"`
	CoderUserID uuid.UUID  `json:"coder_user_id"`
	Username    string     `json:"username"`
	Namespace   string     `json:"namespace"`
	QuotaBytes  int64      `json:"quota_bytes"`
	Attempt     int        `json:"attempt"`
	LeaseID     uuid.UUID  `json:"lease_id"`
	WorkerID    string     `json:"worker_id"`
	LeasedUntil *time.Time `json:"leased_until"`
}

// StorageTaskReport is W1's idempotent result. READY requires the full evidence
// set; a report without it is rejected rather than treated as "not failed".
type StorageTaskReport struct {
	TaskID         uuid.UUID  `json:"task_id"`
	CoderUserID    uuid.UUID  `json:"coder_user_id"`
	Namespace      string     `json:"namespace"`
	Attempt        int        `json:"attempt"`
	LeaseID        uuid.UUID  `json:"lease_id"`
	WorkerID       string     `json:"worker_id"`
	LeasedUntil    *time.Time `json:"leased_until"`
	Status         string     `json:"status"`
	Claim          string     `json:"claim"`
	Volume         string     `json:"volume"`
	UID            *int       `json:"uid"`
	GID            *int       `json:"gid"`
	ProjectID      *int       `json:"project_id"`
	HardLimitBytes *int64     `json:"hard_limit_bytes"`
	Enforce        string     `json:"enforce"`
	NamespaceReady *bool      `json:"namespace_ready"`
	HomeReady      *bool      `json:"home_ready"`
	ExportVerified *bool      `json:"export_verified"`
	ExportState    string     `json:"export_state"`
	ErrorCode      string     `json:"error_code"`
	ErrorMessage   string     `json:"error_message"`
	Retryable      bool       `json:"retryable"`
}
