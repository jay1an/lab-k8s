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

func (s *Server) handleExtraLeaseVerify(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if id.Service == "pilot-expiry" && len(s.PilotOwners) != 1 {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "pilot expiry scope is not configured"))
		return
	}
	var body struct {
		OwnerID       uuid.UUID `json:"owner_id"`
		WorkspaceID   uuid.UUID `json:"workspace_id"`
		BuildID       uuid.UUID `json:"build_id"`
		ReservationID uuid.UUID `json:"reservation_id"`
		GrantID       uuid.UUID `json:"grant_id"`
		SpecRevision  int64     `json:"spec_revision"`
		Namespace     string    `json:"namespace"`
		ExpiresAt     string    `json:"expires_at"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.OwnerID == uuid.Nil || body.WorkspaceID == uuid.Nil || body.GrantID == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "owner_id, workspace_id and grant_id are required"))
		return
	}
	if id.Service == "pilot-expiry" && !s.pilotOwnerAllowed(body.OwnerID) {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "owner is outside the pilot scope"))
		return
	}
	var exp time.Time
	if body.ExpiresAt != "" {
		t, err := time.Parse(time.RFC3339, body.ExpiresAt)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "expires_at must be RFC3339"))
			return
		}
		exp = t
	}
	check, err := s.Store.VerifyExtraLease(r.Context(), body.OwnerID, body.WorkspaceID, body.GrantID,
		store.ExtraLeaseExpectation{BuildID: body.BuildID, ReservationID: body.ReservationID,
			SpecRevision: body.SpecRevision, Namespace: body.Namespace, ExpiresAt: exp}, s.now().UTC())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, check)
}
