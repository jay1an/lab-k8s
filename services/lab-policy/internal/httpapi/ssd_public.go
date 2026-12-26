package httpapi

import (
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

// Workers use the lease, execution and backend fields on model.SSDTask.
// Both students and administrators only need progress from public routes.
type ssdTaskView struct {
	TaskID           uuid.UUID  `json:"task_id"`
	SpaceID          uuid.UUID  `json:"space_id"`
	OwnerID          uuid.UUID  `json:"owner_id"`
	Operation        string     `json:"operation"`
	Status           string     `json:"status"`
	DesiredBytes     *int64     `json:"desired_bytes"`
	Attempt          int        `json:"attempt"`
	Revision         int64      `json:"revision"`
	Trigger          string     `json:"trigger"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at"`
	CompletedAt      *time.Time `json:"completed_at"`
	ErrorCode        string     `json:"error_code,omitempty"`
	ErrorMessage     string     `json:"error_message,omitempty"`
	CreatedAt        time.Time  `json:"created_at"`
	UpdatedAt        time.Time  `json:"updated_at"`
}

func publicSSDTask(t model.SSDTask) ssdTaskView {
	return ssdTaskView{
		TaskID: t.TaskID, SpaceID: t.SpaceID, OwnerID: t.OwnerID,
		Operation: t.Operation, Status: t.Status, DesiredBytes: t.DesiredBytes,
		Attempt: t.Attempt, Revision: t.Revision, Trigger: t.Trigger,
		SourceSnapshotAt: t.SourceSnapshotAt, CompletedAt: t.CompletedAt,
		ErrorCode: t.ErrorCode, ErrorMessage: t.ErrorMessage,
		CreatedAt: t.CreatedAt, UpdatedAt: t.UpdatedAt,
	}
}
