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

func (s *Server) handleRegisterHomeIdentity(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var b struct {
		OwnerID       uuid.UUID `json:"owner_id"`
		UID           int       `json:"uid"`
		GID           int       `json:"gid"`
		LinuxUsername string    `json:"linux_username"`
	}
	if err := json.NewDecoder(r.Body).Decode(&b); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	x, err := s.Store.RegisterHomeIdentity(r.Context(), b.OwnerID, b.UID, b.GID, b.LinuxUsername, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, x)
}

type publicHomeBackup struct {
	BackupID         uuid.UUID  `json:"backup_id"`
	OwnerID          uuid.UUID  `json:"owner_id"`
	Status           string     `json:"status"`
	Trigger          string     `json:"trigger"`
	Generation       string     `json:"generation"`
	ConsistencyMode  string     `json:"consistency_mode"`
	SourceSnapshotAt *time.Time `json:"source_snapshot_at"`
	CompletedAt      *time.Time `json:"completed_at"`
	Files            int64      `json:"files"`
	Bytes            int64      `json:"bytes"`
	ErrorCode        string     `json:"error_code"`
	ErrorMessage     string     `json:"error_message"`
	CreatedAt        time.Time  `json:"created_at"`
	UpdatedAt        time.Time  `json:"updated_at"`
}

func publicHomeBackupView(b store.HomeBackup) publicHomeBackup {
	return publicHomeBackup{BackupID: b.BackupID, OwnerID: b.OwnerID, Status: b.Status,
		Trigger: b.Trigger, Generation: b.Generation, ConsistencyMode: b.ConsistencyMode,
		SourceSnapshotAt: b.SourceSnapshotAt, CompletedAt: b.CompletedAt, Files: b.Files,
		Bytes: b.Bytes, ErrorCode: b.ErrorCode, ErrorMessage: b.ErrorMessage,
		CreatedAt: b.CreatedAt, UpdatedAt: b.UpdatedAt}
}

func publicHomeBackupItems(items []store.HomeBackup) (out []publicHomeBackup, active, latest *publicHomeBackup) {
	out = make([]publicHomeBackup, 0, len(items))
	for i := range items {
		v := publicHomeBackupView(items[i])
		out = append(out, v)
		if items[i].Status == "PENDING" || items[i].Status == "RUNNING" {
			active = &v
		}
		if latest == nil {
			latest = &v
		}
	}
	return out, active, latest
}

func (s *Server) homeBackupSettingsView(r *http.Request, owner uuid.UUID) (map[string]any, error) {
	x, err := s.Store.HomeBackupSettings(r.Context(), owner)
	if err != nil {
		return nil, err
	}
	items, err := s.Store.ListHomeBackups(r.Context(), owner)
	if err != nil {
		return nil, err
	}
	_, active, latest := publicHomeBackupItems(items)
	targetState := "UNAVAILABLE"
	if s.HomeBackupTarget != "" {
		targetState = "READY"
	}
	scheduled, err := s.Store.HomeBackupScheduled(r.Context(), owner)
	if err != nil {
		return nil, err
	}
	scheduledView := map[string]any{"state": "unknown", "observed_at": nil, "completed_at": nil,
		"last_success_at": nil, "reason_code": nil}
	lastConfirmed := x.LastSuccessAt
	if scheduled != nil {
		scheduledView = map[string]any{"state": scheduled.State, "observed_at": scheduled.ObservedAt,
			"completed_at": scheduled.CompletedAt, "last_success_at": scheduled.LastSuccessAt,
			"reason_code": scheduled.ReasonCode, "platform_daily": scheduled.JobName == store.PlatformDailyJob}
		if lastConfirmed == nil || (scheduled.LastSuccessAt != nil && scheduled.LastSuccessAt.After(*lastConfirmed)) {
			lastConfirmed = scheduled.LastSuccessAt
		}
	}
	return map[string]any{"owner_id": x.OwnerID, "enabled": x.Enabled,
		"frequency": x.Frequency, "last_attempt_at": x.LastAttemptAt, "last_success_at": x.LastSuccessAt,
		"target_configured": s.HomeBackupTarget != "", "target_state": targetState,
		"scheduled": scheduledView, "last_confirmed_success_at": lastConfirmed,
		"active": active, "latest": latest}, nil
}

func (s *Server) handleGetHomeBackupSettings(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	view, err := s.homeBackupSettingsView(r, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, view)
}
func (s *Server) handleListHomeBackups(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	items, err := s.Store.ListHomeBackups(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	views, active, latest := publicHomeBackupItems(items)
	writeJSON(w, http.StatusOK, map[string]any{"items": views, "active": active, "latest": latest})
}

func (s *Server) handleSetHomeBackupSettings(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	var b struct {
		Enabled   bool   `json:"enabled"`
		Frequency string `json:"frequency"`
	}
	if err := json.NewDecoder(r.Body).Decode(&b); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if _, err := s.Store.SetHomeBackupSettings(r.Context(), id.SubjectID, b.Enabled, b.Frequency, s.now()); err != nil {
		writeErr(w, r, err)
		return
	}
	view, err := s.homeBackupSettingsView(r, id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, view)
}
func (s *Server) handleRequestHomeBackup(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if s.HomeBackupTarget == "" {
		writeErr(w, r, model.NewError(model.CodeUnavailable, "Home backup target is not configured"))
		return
	}
	x, err := s.Store.RequestHomeBackup(r.Context(), id.SubjectID, "manual", s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, publicHomeBackupView(*x))
}
func (s *Server) handleReportHomeBackup(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	bid, err := uuid.Parse(r.PathValue("backup_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid backup id"))
		return
	}
	var b struct {
		OwnerID          uuid.UUID  `json:"owner_id"`
		Status           string     `json:"status"`
		Generation       string     `json:"generation"`
		ConsistencyMode  string     `json:"consistency_mode"`
		SourceSnapshotAt *time.Time `json:"source_snapshot_at"`
		CompletedAt      *time.Time `json:"completed_at"`
		Files            int64      `json:"files"`
		Bytes            int64      `json:"bytes"`
		ErrorCode        string     `json:"error_code"`
		ErrorMessage     string     `json:"error_message"`
		Attempt          int        `json:"attempt"`
		LeaseID          uuid.UUID  `json:"lease_id"`
		WorkerID         string     `json:"worker_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&b); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	x, err := s.Store.ReportHomeBackup(r.Context(), bid, b.OwnerID, b.Status, b.Generation, b.ConsistencyMode, b.SourceSnapshotAt, b.CompletedAt, b.Files, b.Bytes, b.ErrorCode, b.ErrorMessage, b.Attempt, b.LeaseID, b.WorkerID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, x)
}
