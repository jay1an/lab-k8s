package httpapi

import (
	"encoding/json"
	"net/http"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleRecordScheduledHomeBackup(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var b struct {
		OwnerID     uuid.UUID `json:"owner_id"`
		RunID       string    `json:"run_id"`
		JobName     string    `json:"job_name"`
		PVCUID      string    `json:"pvc_uid"`
		Volume      string    `json:"volume"`
		State       string    `json:"state"`
		ReasonCode  string    `json:"reason_code"`
		ObservedAt  string    `json:"observed_at"`
		CompletedAt *string   `json:"completed_at"`
		BackupUID   string    `json:"backup_uid"`
		BackupName  string    `json:"backup_name"`
	}
	if err := json.NewDecoder(r.Body).Decode(&b); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	observed, err := time.Parse(time.RFC3339, b.ObservedAt)
	if err != nil || b.OwnerID == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "owner_id and RFC3339 observed_at are required"))
		return
	}
	var completed *time.Time
	if b.CompletedAt != nil && *b.CompletedAt != "" {
		t, err := time.Parse(time.RFC3339, *b.CompletedAt)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "completed_at must be RFC3339"))
			return
		}
		completed = &t
	}
	x, accepted, err := s.Store.RecordHomeBackupSnapshot(r.Context(), store.HomeBackupSnapshotInput{
		OwnerID: b.OwnerID, RunID: b.RunID, JobName: b.JobName, PVCUID: b.PVCUID, Volume: b.Volume,
		State: b.State, ReasonCode: b.ReasonCode, ObservedAt: observed, CompletedAt: completed,
		BackupUID: b.BackupUID, BackupName: b.BackupName})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"owner_id": x.OwnerID, "run_id": x.RunID,
		"accepted": accepted, "state": x.State, "observed_at": x.ObservedAt,
		"last_success_at": x.LastSuccessAt})
}
