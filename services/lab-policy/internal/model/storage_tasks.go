package model

import (
	"github.com/google/uuid"
	"time"
)

// StorageTask is one home provisioning job handed to W1.
type StorageTask struct {
	TaskID      uuid.UUID  `json:"task_id"`
	CoderUserID uuid.UUID  `json:"coder_user_id"`
	Username    string     `json:"username"`
	Namespace   string     `json:"namespace"`
	QuotaBytes  int64      `json:"quota_bytes"`
	Attempt     int        `json:"attempt"`
	LeasedUntil *time.Time `json:"leased_until,omitempty"`
}

// StorageTaskReport is W1's idempotent result.
type StorageTaskReport struct {
	Status         string `json:"status"`
	Attempt        int    `json:"attempt,omitempty"`
	Claim          string `json:"claim,omitempty"`
	Volume         string `json:"volume,omitempty"`
	UID            *int   `json:"uid,omitempty"`
	GID            *int   `json:"gid,omitempty"`
	ProjectID      *int   `json:"project_id,omitempty"`
	HardLimitBytes *int64 `json:"hard_limit_bytes,omitempty"`
	Enforce        string `json:"enforce,omitempty"`
	NamespaceReady *bool  `json:"namespace_ready,omitempty"`
	ExportVerified *bool  `json:"export_verified,omitempty"`
	ErrorCode      string `json:"error_code,omitempty"`
	ErrorMessage   string `json:"error_message,omitempty"`
	Retryable      bool   `json:"retryable,omitempty"`
}
