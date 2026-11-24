package model

import (
	"encoding/json"
	"time"
)
import "github.com/google/uuid"

type SSDSpace struct {
	SpaceID            uuid.UUID `json:"space_id"`
	OwnerID            uuid.UUID `json:"owner_id"`
	Status             string    `json:"status"`
	SourceNode         string    `json:"source_node"`
	Namespace          string    `json:"namespace"`
	BackendID          string    `json:"backend_id,omitempty"`
	BackendReady       bool      `json:"backend_ready"`
	BindingReady       bool      `json:"binding_ready"`
	Claim              string    `json:"claim"`
	StoragePath        string    `json:"storage_path"`
	PVName             string    `json:"pv"`
	UID                *int      `json:"uid"`
	GID                *int      `json:"gid"`
	ProjectID          *int      `json:"project_id"`
	DesiredBytes       *int64    `json:"desired_bytes"`
	EffectiveBytes     *int64    `json:"effective_bytes"`
	UsedBytes          *int64    `json:"used_bytes"`
	LastErrorCode      string    `json:"last_error_code,omitempty"`
	LastErrorMessage   string    `json:"last_error_message,omitempty"`
	LastErrorRetryable bool      `json:"last_error_retryable,omitempty"`
	Revision           int64     `json:"revision"`
	CreatedAt          time.Time `json:"created_at"`
	UpdatedAt          time.Time `json:"updated_at"`
}

func (s SSDSpace) FreeBytes() *int64 {
	if s.EffectiveBytes == nil || s.UsedBytes == nil {
		return nil
	}
	v := *s.EffectiveBytes - *s.UsedBytes
	if v < 0 {
		v = 0
	}
	return &v
}

type SSDExecution struct {
	BackendID       string `json:"backend_id"`
	Node            string `json:"node"`
	Mountpoint      string `json:"mountpoint"`
	StorageRoot     string `json:"storage_root"`
	FilesystemUUID  string `json:"filesystem_uuid"`
	UID             int    `json:"uid"`
	GID             int    `json:"gid"`
	ProjectID       int    `json:"project_id"`
	InodeLimit      int64  `json:"inode_limit"`
	BackupProfileID string `json:"backup_profile_id"`
	StoragePath     string `json:"storage_path"`
}

type SSDTask struct {
	TaskID           uuid.UUID     `json:"task_id"`
	SpaceID          uuid.UUID     `json:"space_id"`
	OwnerID          uuid.UUID     `json:"owner_id"`
	Operation        string        `json:"operation"`
	Status           string        `json:"status"`
	DesiredBytes     *int64        `json:"desired_bytes"`
	LeaseID          *uuid.UUID    `json:"lease_id,omitempty"`
	WorkerID         string        `json:"worker_id,omitempty"`
	Attempt          int           `json:"attempt"`
	Revision         int64         `json:"revision"`
	Execution        *SSDExecution `json:"execution,omitempty"`
	LeaseUntil       *time.Time    `json:"lease_until,omitempty"`
	Trigger          string        `json:"trigger"`
	SourceSnapshotAt *time.Time    `json:"source_snapshot_at"`
	CompletedAt      *time.Time    `json:"completed_at"`
	ErrorCode        string        `json:"error_code,omitempty"`
	ErrorMessage     string        `json:"error_message,omitempty"`
	CreatedAt        time.Time     `json:"created_at"`
	UpdatedAt        time.Time     `json:"updated_at"`
}

type SSDSyncSettings struct {
	OwnerID       uuid.UUID  `json:"owner_id"`
	Enabled       bool       `json:"enabled"`
	Frequency     string     `json:"frequency"`
	LastAttemptAt *time.Time `json:"last_attempt_at"`
	LastSuccessAt *time.Time `json:"last_success_at"`
	UpdatedAt     time.Time  `json:"updated_at"`
}

type SSDTaskReport struct {
	TaskID           uuid.UUID       `json:"task_id"`
	OwnerID          uuid.UUID       `json:"owner_id"`
	Revision         int64           `json:"revision"`
	Attempt          int             `json:"attempt"`
	LeaseID          uuid.UUID       `json:"lease_id"`
	WorkerID         string          `json:"worker_id"`
	Status           string          `json:"status"`
	EffectiveBytes   *int64          `json:"effective_bytes,omitempty"`
	UsedBytes        *int64          `json:"used_bytes,omitempty"`
	SourceSnapshotAt *time.Time      `json:"source_snapshot_at,omitempty"`
	BackendEvidence  json.RawMessage `json:"backend_evidence,omitempty"`
	BackupGeneration string          `json:"backup_generation,omitempty"`
	ConsistencyMode  string          `json:"consistency_mode,omitempty"`
	Files            int64           `json:"files,omitempty"`
	Bytes            int64           `json:"bytes,omitempty"`
	CompletedAt      *time.Time      `json:"completed_at,omitempty"`
	ErrorCode        string          `json:"error_code,omitempty"`
	ErrorMessage     string          `json:"error_message,omitempty"`
}
