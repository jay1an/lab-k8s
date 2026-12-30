package httpapi

import (
	"net/http"
	"net/url"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/gpuhistory"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleCreditOverview(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if !s.requireAdmin(w, r, id) {
		return
	}
	q, err := url.ParseQuery(r.URL.RawQuery)
	if err != nil || len(q) > 0 && (len(q) != 1 || len(q["period"]) != 1 || len(q.Get("period")) != 7) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "unsupported GPU overview query"))
		return
	}
	v, err := s.Store.GPUCreditOverview(r.Context(), q.Get("period"), s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	// Role hints and the optional verification label only affect display.
	// Resolve them outside the database snapshot, as on the admin roster.
	for i := range v.Items {
		item := &v.Items[i]
		item.Role = s.labelFor(item.Owner, item.Role)
		item.Verification = s.GPUVerificationOwners[item.Owner]
	}
	writeJSON(w, http.StatusOK, v)
}

func (s *Server) handleGPUHistory(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	if !s.requireAdmin(w, r, id) {
		return
	}
	q, err := url.ParseQuery(r.URL.RawQuery)
	valid := err == nil
	for key, values := range q {
		if (key != "date" && key != "grain" && key != "focus") || len(values) != 1 || values[0] == "" {
			valid = false
		}
	}
	now := s.now()
	window, err := gpuhistory.NewWindow(now, q.Get("grain"), q.Get("date"), q.Get("focus"))
	if !valid || err != nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "unsupported GPU history range"))
		return
	}
	result, err := s.Store.GPUHistory(r.Context(), window, now)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	for i := range result.Users {
		u := &result.Users[i]
		u.Verification = s.GPUVerificationOwners[u.Owner]
	}
	writeJSON(w, http.StatusOK, result)
}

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
