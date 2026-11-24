package httpapi

import (
	"encoding/json"
	"net/http"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

func (s *Server) handleClaimHomeBackup(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct{ WorkerID string `json:"worker_id"`; BackendKind string `json:"backend_kind"` }
	_ = json.NewDecoder(r.Body).Decode(&body)
	task, err := s.Store.ClaimHomeBackup(r.Context(), body.WorkerID, body.BackendKind, s.now())
	if err != nil { writeErr(w, r, err); return }
	if task == nil { writeJSON(w, http.StatusOK, map[string]any{"task": nil}); return }
	if space, err := s.Store.GetHome(r.Context(), task.OwnerID); err == nil {
		task.Claim = space.Claim
		task.Volume = space.VolumeName
	}
	writeJSON(w, http.StatusOK, map[string]any{"task": task})
}

func (s *Server) handleReportHomeInit(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var b struct {
		OwnerID  string `json:"owner_id"`
		Attempt  int    `json:"attempt"`
		LeaseID  string `json:"lease_id"`
		PVUID    string `json:"pvc_uid"`
		UID      *int   `json:"uid"`
		GID      *int   `json:"gid"`
	}
	if err := json.NewDecoder(r.Body).Decode(&b); err != nil { writeErr(w, r, model.NewError(model.CodeValidationFailed,"invalid JSON body")); return }
	home, err := s.Store.ReportHomeInit(r.Context(), r.PathValue("task_id"), b.OwnerID, b.Attempt, b.LeaseID, b.PVUID, b.UID, b.GID, s.now())
	if err != nil { writeErr(w, r, err); return }
	writeJSON(w, http.StatusOK, map[string]any{"owner_id": home.CoderUserID, "initialized": true})
}
