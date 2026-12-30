package httpapi

import (
	"net/http"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleMyCredits(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	s.creditStatement(w, r, id.SubjectID)
}

func (s *Server) handleAdminCredits(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if !s.requireAdmin(w, r, id) {
		return
	}
	owner, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil || owner == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid account id"))
		return
	}
	if r.Method == http.MethodPost {
		var addition store.CreditAddition
		if !readRequestObject(w, r, &addition) {
			return
		}
		if err = s.Store.AddSimulationCredits(r.Context(), owner, id.SubjectID, addition, s.now()); err != nil {
			writeErr(w, r, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]bool{"recorded": true})
		return
	}
	s.creditStatement(w, r, owner)
}

func (s *Server) creditStatement(w http.ResponseWriter, r *http.Request, owner uuid.UUID) {
	noStore(w)
	q := r.URL.Query()
	for field, values := range q {
		if (field != "period" && field != "cursor") || len(values) != 1 || len(values[0]) > 160 {
			writeErr(w, r, model.NewError(model.CodeValidationFailed, "unsupported GPU credit query"))
			return
		}
	}
	result, err := s.Store.GPUCredits(r.Context(), owner, q.Get("period"), q.Get("cursor"), s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, result)
}
