package httpapi

import (
	"net/http"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) handleResourceTemplates(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	noStore(w)
	if r.Method == http.MethodGet {
		items, err := s.Store.ResourceTemplates(r.Context())
		if err != nil {
			writeErr(w, r, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"items": items})
		return
	}
	key, err := uuid.Parse(r.PathValue("template_id"))
	if err != nil || key == uuid.Nil {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid template id"))
		return
	}
	var body struct {
		Revision *int64 `json:"expected_revision"`
		Spec     *struct {
			Name           string  `json:"name"`
			Cores          int     `json:"cores"`
			MemoryGiB      int     `json:"memory_gib"`
			Workspaces     int     `json:"workspaces"`
			HomeGiB        int     `json:"home_gib"`
			GPUs           *int    `json:"gpus"`
			Training       *string `json:"training"`
			MonthlyCredits *int    `json:"monthly_credits"`
		} `json:"spec"`
	}
	if !readRequestObject(w, r, &body) {
		return
	}
	v := body.Spec
	if body.Revision == nil || (r.Method == http.MethodPut) != (v != nil) || (v != nil && (v.GPUs == nil || v.Training == nil || v.MonthlyCredits == nil)) {
		writeErr(w, r, model.NewError(model.CodeValidationFailed, "missing or unexpected template fields"))
		return
	}
	var spec *store.TemplateSpec
	if v != nil {
		spec = &store.TemplateSpec{Name: v.Name, Cores: v.Cores, MemoryGiB: v.MemoryGiB, Workspaces: v.Workspaces,
			HomeGiB: v.HomeGiB, GPUs: *v.GPUs, Training: *v.Training, MonthlyCredits: *v.MonthlyCredits}
	}
	t, err := s.Store.ChangeResourceTemplate(r.Context(), id.SubjectID, store.TemplateRef{ID: key, Revision: *body.Revision}, spec)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if t == nil {
		writeJSON(w, http.StatusOK, map[string]bool{"archived": true})
		return
	}
	writeJSON(w, http.StatusOK, t)
}
