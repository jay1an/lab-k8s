package httpapi

import (
	"net/http"

	"lab.internal/lab-policy/internal/auth"
)

func (s *Server) handleClaimHomeBackup(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	body, ok := readStorageClaim(w, r)
	if !ok {
		return
	}
	task, err := s.Store.ClaimHomeBackup(r.Context(), body.WorkerID, *body.BackendKind, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if task == nil {
		writeJSON(w, http.StatusOK, map[string]any{"task": nil})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"task": task})
}

func (s *Server) handleReportHomeInit(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var b struct {
		OwnerID string `json:"owner_id"`
		Attempt int    `json:"attempt"`
		LeaseID string `json:"lease_id"`
		PVCUID  string `json:"pvc_uid"`
		UID     *int   `json:"uid"`
		GID     *int   `json:"gid"`
	}
	if !readRequestObject(w, r, &b) {
		return
	}
	home, err := s.Store.ReportHomeInit(r.Context(), r.PathValue("task_id"), b.OwnerID, b.Attempt, b.LeaseID, b.PVCUID, b.UID, b.GID, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"owner_id": home.CoderUserID, "initialized": true})
}
