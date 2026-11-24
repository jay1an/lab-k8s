package httpapi

import (
	"encoding/json"
	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"net/http"
)

// --- W1: storage tasks ------------------------------------------------------

func (s *Server) handleClaimTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		WorkerID    string `json:"worker_id"`
		WaitSeconds int    `json:"wait_seconds"`
		BackendKind string `json:"backend_kind"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	task, err := s.Store.ClaimStorageTaskKind(r.Context(), body.WorkerID, body.BackendKind, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if task == nil {
		writeJSON(w, http.StatusOK, map[string]any{
			"api_version": "lab.internal/v1", "kind": "StorageTask", "task": nil,
		})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"api_version": "lab.internal/v1", "kind": "StorageTask", "task": task,
	})
}

func (s *Server) handleReportTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	taskID, err := uuid.Parse(r.PathValue("task_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid task id"))
		return
	}
	var rep model.StorageTaskReport
	if err := json.NewDecoder(r.Body).Decode(&rep); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	home, err := s.Store.ReportStorageTask(r.Context(), taskID, rep, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, home)
}
