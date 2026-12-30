package httpapi

import (
	"net/http"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleStudentSetup(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	owner, err := uuid.Parse(r.PathValue("coder_user_id"))
	if err != nil || owner == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid user id"))
		return
	}
	if r.Method == http.MethodGet {
		view, err := s.Store.StudentSetup(r.Context(), owner)
		if err != nil {
			writeErr(w, r, err)
			return
		}
		if !s.StudentEnrollment && view.Stage == "available" {
			view = &store.StudentSetup{Stage: "blocked", Reason: "disabled"}
		}
		writeJSON(w, http.StatusOK, view)
		return
	}
	if !s.StudentEnrollment {
		writeErr(w, r, model.NewError(model.CodeConflict, "student onboarding is disabled").WithDetail("reason", "disabled"))
		return
	}
	var body struct {
		Username string             `json:"username"`
		Profile  string             `json:"profile"`
		Template *store.TemplateRef `json:"template"`
	}
	if !readRequestObject(w, r, &body) {
		return
	}
	view, err := s.Store.EnrollFromProfile(r.Context(), owner, id.SubjectID, body.Username, body.Profile, body.Template, s.now())
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, view)
}
