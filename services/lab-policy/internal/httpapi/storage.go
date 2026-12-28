package httpapi

import (
	"net/http"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

type storageClaim struct {
	WorkerID    string  `json:"worker_id"`
	WaitSeconds int     `json:"wait_seconds"`
	BackendKind *string `json:"backend_kind"`
}

func readStorageClaim(w http.ResponseWriter, r *http.Request) (*storageClaim, bool) {
	// Older workers omit the backend. An explicit null or parse failure must
	// never select their queue by accident.
	b := &storageClaim{BackendKind: new(string)}
	if !readRequestObject(w, r, b) {
		return nil, false
	}
	if b.BackendKind == nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "backend_kind cannot be null"))
		return nil, false
	}
	return b, true
}

func (s *Server) handleClaimTask(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	body, ok := readStorageClaim(w, r)
	if !ok {
		return
	}
	task, err := s.Store.ClaimStorageTaskKind(r.Context(), body.WorkerID, *body.BackendKind, s.now())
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
	if !readStrictObject(w, r, &rep, 32<<10) {
		return
	}
	home, err := s.Store.ReportStorageTask(r.Context(), taskID, rep, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, home)
}
