package httpapi

import (
	"encoding/json"
	"net/http"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// The runtime checks an observed Pod against the stored workspace binding.

func (s *Server) handleDecide(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		APIVersion string `json:"api_version"`
		Kind       string `json:"kind"`
		Subject    struct {
			UserID        uuid.UUID `json:"user_id"`
			Namespace     string    `json:"namespace"`
			WorkspaceID   uuid.UUID `json:"workspace_id"`
			BuildID       uuid.UUID `json:"build_id"`
			ReservationID uuid.UUID `json:"reservation_id"`
			SpecRevision  int64     `json:"spec_revision"`
		} `json:"subject"`
		Request struct {
			UID                   string       `json:"uid"`
			Operation             string       `json:"operation"`
			Kind                  string       `json:"kind"`
			Name                  string       `json:"name"`
			Pool                  model.PoolID `json:"pool"`
			CPUMillicores         int64        `json:"cpu_millicores"`
			MemoryBytes           int64        `json:"memory_bytes"`
			EphemeralStorageBytes int64        `json:"ephemeral_storage_bytes"`
			GPUCount              int          `json:"gpu_count"`
		} `json:"request"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if body.Subject.UserID == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "subject.user_id is required"))
		return
	}
	dec, err := s.Store.Decide(r.Context(), store.DecideInput{
		SubjectID: body.Subject.UserID, WorkspaceID: body.Subject.WorkspaceID,
		BuildID: body.Subject.BuildID, ReservationID: body.Subject.ReservationID, SpecRevision: body.Subject.SpecRevision,
		Namespace: body.Subject.Namespace, Pool: body.Request.Pool,
		CPUMillicores: body.Request.CPUMillicores, MemoryBytes: body.Request.MemoryBytes,
		GPUs: body.Request.GPUCount, Now: s.now(),
	})
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if dec.Allow {
		approved := s.PublicVolumeClaims[body.Subject.UserID]
		if approved == nil {
			approved = []string{}
		}
		dec.Constraints.PublicVolumeClaims = approved
		dec.Constraints.Exchange = s.effectiveExchange(dec.Constraints.Exchange)
	}
	resp := map[string]any{
		"allow": dec.Allow, "decision_id": dec.DecisionID.String(),
		"constraints": dec.Constraints,
	}
	if !dec.Allow {
		resp["code"] = dec.Code
		resp["reason"] = dec.Reason
	}
	writeJSON(w, http.StatusOK, resp)
}

// Runtime projections and observations share the controller API.

func (s *Server) handleDesiredState(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	ds, err := s.Store.DesiredStateSnapshot(r.Context())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	for i := range ds.Users {
		approved := s.PublicVolumeClaims[ds.Users[i].UserID]
		if approved == nil {
			approved = []string{}
		}
		ds.Users[i].PublicVolumeClaims = approved
		ds.Users[i].Exchange = s.effectiveExchange(ds.Users[i].Exchange)
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"api_version": "lab.internal/v1", "kind": "DesiredState", "version": 1,
		"generated_at": s.now(), "revision": ds.Revision,
		"provisioner": map[string]string{"namespace": s.ProvisionerNamespace, "service_account": s.ProvisionerSA},
		"coder":       map[string]any{"namespace": s.CoderNamespace, "service": s.CoderService, "service_port": s.CoderServicePort},
		"users":       ds.Users,
	})
}

func (s *Server) handleNamespaceStatus(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		Statuses []model.NamespaceStatusRow `json:"statuses"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	accepted, err := s.Store.RecordNamespaceStatuses(r.Context(), body.Statuses, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, map[string]int{"accepted": accepted, "rejected": len(body.Statuses) - accepted})
}

func (s *Server) handleObservations(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var body struct {
		Observations []store.Observation `json:"observations"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	accepted, rejected, err := s.Store.RecordObservations(r.Context(), body.Observations)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if rejected == nil {
		rejected = []store.Rejection{}
	}
	// The v1 envelope includes drifts. This endpoint acknowledges
	// individual observations and does not evaluate a full inventory.
	writeJSON(w, http.StatusAccepted, map[string]any{
		"accepted": accepted, "rejected": rejected, "drifts": []struct{}{},
	})
}

func (s *Server) handleWorkspaceReleased(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	ws, err := uuid.Parse(r.PathValue("workspace_id"))
	if err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid workspace id"))
		return
	}
	var req store.ReleasedRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid JSON body"))
		return
	}
	if req.WorkspaceID != uuid.Nil && req.WorkspaceID != ws {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "workspace id mismatch in body"))
		return
	}
	req.WorkspaceID = ws
	ok, res, err := s.Store.ReleaseInstance(r.Context(), req, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	out := map[string]any{"released": ok}
	if res != nil {
		out["reservation"] = res
	}
	writeJSON(w, http.StatusOK, out)
}
