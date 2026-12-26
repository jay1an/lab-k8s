package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func ssdView(s *model.SSDSpace) map[string]any {
	if s == nil {
		return map[string]any{"space_id": nil, "owner_id": nil, "status": "NOT_CONFIGURED",
			"source_node": "", "namespace": "", "uid": nil, "gid": nil, "project_id": nil,
			"desired_bytes": nil, "effective_bytes": nil, "used_bytes": nil, "free_bytes": nil,
			"last_error": nil, "revision": 0, "updated_at": nil}
	}
	var lastError any
	if s.LastErrorCode != "" || s.LastErrorMessage != "" {
		lastError = map[string]any{"code": s.LastErrorCode, "message": s.LastErrorMessage, "retryable": s.LastErrorRetryable}
	}
	return map[string]any{"space_id": s.SpaceID, "owner_id": s.OwnerID, "status": s.Status,
		"source_node": s.SourceNode, "namespace": s.Namespace, "uid": s.UID, "gid": s.GID,
		"project_id": s.ProjectID, "desired_bytes": s.DesiredBytes, "effective_bytes": s.EffectiveBytes,
		"used_bytes": s.UsedBytes, "free_bytes": s.FreeBytes(), "last_error": lastError,
		"revision": s.Revision, "updated_at": s.UpdatedAt}
}

func (s *Server) handleMySSD(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	space, err := s.Store.GetSSDSpace(r.Context(), id.SubjectID)
	if err == store.ErrNotFound {
		writeJSON(w, http.StatusOK, ssdView(nil))
		return
	}
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, ssdView(space))
}

func (s *Server) handleMySSDSyncSettings(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	set, err := s.Store.GetSSDSyncSettings(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	var active any
	if task, err := s.Store.ActiveSSDSyncTask(r.Context(), id.SubjectID); err == nil {
		active = publicSSDTask(*task)
	} else if err != store.ErrNotFound {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"owner_id": set.OwnerID, "enabled": set.Enabled,
		"frequency": set.Frequency, "last_attempt_at": set.LastAttemptAt,
		"last_success_at": set.LastSuccessAt, "active_task": active})
}

func (s *Server) handleUpdateMySSDSyncSettings(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	enabled, frequency, ok := readSchedule(w, r)
	if !ok {
		return
	}
	set, err := s.Store.SetSSDSyncSettings(r.Context(), id.SubjectID, enabled, frequency, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, set)
}

func (s *Server) handleRequestMySSDSync(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	task, err := s.Store.RequestSSDSync(r.Context(), id.SubjectID, "manual", s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, publicSSDTask(*task))
}

func (s *Server) handleAdminGetSSD(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	space, err := s.Store.GetSSDSpace(r.Context(), uid)
	if err == store.ErrNotFound {
		writeJSON(w, http.StatusOK, ssdView(nil))
		return
	}
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, ssdView(space))
}

func (s *Server) handleAdminSetSSDDesired(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	var body struct {
		DesiredBytes int64  `json:"desired_bytes"`
		Reason       string `json:"reason"`
	}
	if !readRequestObject(w, r, &body) {
		return
	}
	space, err := s.Store.SetSSDDesired(r.Context(), uid, id.SubjectID, body.DesiredBytes, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, ssdView(space))
}

func (s *Server) handleAdminProvisionSSD(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	uid, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	var body struct {
		DesiredBytes int64 `json:"desired_bytes"`
	}
	// Only an empty request is a retry. A malformed resize must never enqueue one.
	if r.Body != http.NoBody {
		if !readRequestObject(w, r, &body) {
			return
		}
		space, err := s.Store.SetSSDDesired(r.Context(), uid, id.SubjectID, body.DesiredBytes, s.now())
		if err != nil {
			writeErr(w, r, err)
			return
		}
		writeJSON(w, http.StatusOK, ssdView(space))
		return
	}
	task, err := s.Store.RetrySSDProvision(r.Context(), uid, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, publicSSDTask(*task))
}

func (s *Server) handleAdminListSSDTasks(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	items, err := s.Store.ListSSDTasks(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	views := make([]ssdTaskView, len(items))
	for i, t := range items {
		views[i] = publicSSDTask(t)
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": views})
}

func (s *Server) handleRegisterSSDIdentity(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		OwnerID   uuid.UUID `json:"owner_id"`
		BackendID string    `json:"backend_id"`
		UID       int       `json:"uid"`
		GID       int       `json:"gid"`
		ProjectID int       `json:"project_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if err := s.Store.RegisterSSDIdentity(r.Context(), body.OwnerID, body.BackendID, body.UID, body.GID, body.ProjectID, s.now()); err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusCreated, map[string]any{"owner_id": body.OwnerID, "backend_id": body.BackendID})
}

func (s *Server) handleClaimSSDTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		WorkerID  string `json:"worker_id"`
		BackendID string `json:"backend_id"`
		Node      string `json:"node"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.WorkerID == "" {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "worker_id is required"))
		return
	}
	task, err := s.Store.ClaimSSDTaskScoped(r.Context(), body.WorkerID, body.BackendID, body.Node, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if task == nil {
		writeJSON(w, http.StatusOK, map[string]any{"task": nil})
		return
	}
	if backend, err := s.Store.SSDBackendForSpace(r.Context(), task.SpaceID); err == nil {
		space, serr := s.Store.GetSSDSpace(r.Context(), task.OwnerID)
		if serr != nil || space.UID == nil || space.GID == nil || space.ProjectID == nil || space.StoragePath == "" {
			writeErr(w, r, model.NewError(model.CodeConflict, "no registered personal SSD identity for this task"))
			return
		}
		task.Execution = &model.SSDExecution{BackendID: backend.BackendID, Node: backend.Node,
			Mountpoint: backend.Mountpoint, StorageRoot: backend.StorageRoot, StoragePath: space.StoragePath,
			FilesystemUUID: backend.FilesystemUUID.String(), UID: *space.UID, GID: *space.GID,
			ProjectID: *space.ProjectID, InodeLimit: backend.InodeLimit,
			BackupProfileID: backend.BackupProfileID}
	}
	writeJSON(w, http.StatusOK, map[string]any{"task": task})
}

func (s *Server) handleSSDBindingStatus(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	spaceID, err := uuid.Parse(r.PathValue("space_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid space id"))
		return
	}
	var envelope struct {
		OwnerID  uuid.UUID                 `json:"owner_id"`
		Revision int64                     `json:"revision"`
		Ready    bool                      `json:"ready"`
		Evidence *store.SSDBindingEvidence `json:"evidence"`
	}
	if err := json.NewDecoder(r.Body).Decode(&envelope); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if envelope.Evidence == nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "binding evidence is required"))
		return
	}
	ev := *envelope.Evidence
	ev.OwnerID, ev.Revision, ev.Ready = envelope.OwnerID, envelope.Revision, envelope.Ready
	space, err := s.Store.ReportSSDBindingEvidence(r.Context(), spaceID, ev, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, ssdView(space))
}

func (s *Server) handleRenewSSDTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	id, err := uuid.Parse(r.PathValue("task_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid task id"))
		return
	}
	var body struct {
		OwnerID  uuid.UUID `json:"owner_id"`
		Revision int64     `json:"revision"`
		Attempt  int       `json:"attempt"`
		LeaseID  uuid.UUID `json:"lease_id"`
		WorkerID string    `json:"worker_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	task, err := s.Store.RenewSSDTask(r.Context(), id, body.OwnerID, body.Revision, body.Attempt, body.LeaseID, body.WorkerID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, task)
}

func (s *Server) handleReportSSDTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	id, err := uuid.Parse(r.PathValue("task_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid task id"))
		return
	}
	var report model.SSDTaskReport
	if err := json.NewDecoder(r.Body).Decode(&report); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	task, err := s.Store.ReportSSDTask(r.Context(), id, report, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, task)
}

var _ = time.Now

func (s *Server) StartSSDSyncScheduler(ctx context.Context, interval time.Duration) {
	if interval <= 0 {
		return
	}
	go func() {
		ticker := time.NewTicker(interval)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				owners, err := s.Store.DueSSDSyncOwners(ctx, s.now())
				if err != nil {
					s.Logger.Warn("SSD sync scheduler query failed", "err", err)
					continue
				}
				for _, owner := range owners {
					if _, err := s.Store.RequestSSDSync(ctx, owner, "scheduled", s.now()); err != nil {
						s.Logger.Warn("SSD scheduled sync failed", "owner", owner, "err", err)
					}
				}
			}
		}
	}()
}
