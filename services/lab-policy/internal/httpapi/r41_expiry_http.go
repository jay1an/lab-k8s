package httpapi

import (
	"net/http"

	"github.com/google/uuid"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
)

func (s *Server) handleExtraExpirations(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if id.Service == "pilot-expiry" && len(s.PilotOwners) != 1 {
		writeErr(w, r, model.NewError(model.CodeAccessDenied, "pilot expiry scope is not configured"))
		return
	}
	before := s.now().UTC().Add(time.Hour)
	if raw := r.URL.Query().Get("before"); raw != "" {
		t, err := time.Parse(time.RFC3339, raw)
		if err != nil {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "before must be RFC3339"))
			return
		}
		before = t
	}
	items, err := s.Store.ExtraExpirationCandidates(r.Context(), before)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if id.Service == "pilot-expiry" {
		filtered := items[:0]
		for _, it := range items {
			if s.pilotOwnerAllowed(it.OwnerID) {
				filtered = append(filtered, it)
			}
		}
		items = filtered
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items, "before": before.Format(time.RFC3339)})
}

func (s *Server) pilotOwnerAllowed(owner uuid.UUID) bool {
	if len(s.PilotOwners) == 0 {
		return true
	}
	for _, id := range s.PilotOwners {
		if id == owner {
			return true
		}
	}
	return false
}
