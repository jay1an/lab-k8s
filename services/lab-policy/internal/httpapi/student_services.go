package httpapi

import (
	"context"
	"errors"
	"net/http"
	"slices"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (s *Server) studentServicesEnabled() bool {
	for _, role := range s.Tokens {
		if role == "student-sync" {
			return s.Members != nil
		}
	}
	return false
}

func (s *Server) serviceDirectory(r *http.Request, students []store.StudentServices) map[string]any {
	// A directory outage must not hide an existing registration or
	// prevent an admin from checking the status of an earlier action.
	advisors := []members.Advisor{}
	client, err := s.Members.Connect(r.Context())
	if err == nil {
		advisors, err = client.Advisors(r.Context())
	}
	if err != nil {
		advisors = []members.Advisor{}
	}
	return map[string]any{"catalog": model.StudentCapabilities(), "students": students, "advisors": advisors, "advisors_available": err == nil}
}

func validateSelections(ctx context.Context, client *members.Client, options store.StudentOptions) error {
	if err := options.Validate(); err != nil {
		return err
	}
	if len(options.Advisors) == 0 {
		return nil
	}
	choices, err := client.Advisors(ctx)
	if err != nil {
		return err
	}
	for _, key := range options.Advisors {
		if !slices.ContainsFunc(choices, func(v members.Advisor) bool { return v.Key == key }) {
			return store.ErrStudentOptions
		}
	}
	return nil
}

// Account creation and later edits use the same settings. Partial edits
// must not reset other permissions by interpreting omitted fields as false.
type studentInput struct {
	GPUs     *int      `json:"gpus"`
	Training string    `json:"training,omitempty"`
	Exchange *bool     `json:"exchange"`
	Projects *bool     `json:"projects"`
	Advisors *[]string `json:"advisors"`
}

func (v *studentInput) options() (*store.StudentOptions, error) {
	if v.GPUs == nil || v.Exchange == nil || v.Projects == nil || v.Advisors == nil {
		return nil, store.ErrStudentOptions
	}
	out := &store.StudentOptions{GPUs: *v.GPUs, Training: v.Training, Exchange: *v.Exchange, Projects: *v.Projects, Advisors: *v.Advisors}
	return out, out.Validate()
}

func (s *Server) changeStudentServices(w http.ResponseWriter, r *http.Request, actor *auth.Identity) {
	noStore(w)
	if !s.requireAdmin(w, r, actor) {
		return
	}
	if !s.studentServicesEnabled() {
		writeErr(w, r, store.ErrNotFound)
		return
	}
	id, err := uuid.Parse(r.PathValue("id"))
	if err != nil || id == uuid.Nil {
		invalidMember(w, r, "account")
		return
	}
	var change struct {
		Username string        `json:"username"`
		Version  int64         `json:"revision"`
		Action   string        `json:"action"`
		Confirm  string        `json:"confirm,omitempty"`
		Settings *studentInput `json:"settings,omitempty"`
	}
	if !readRequestObject(w, r, &change) {
		return
	}
	if change.Username == "" || change.Version < 1 || (change.Action == "graduate" && change.Confirm != change.Username) {
		invalidMember(w, r, "confirmation")
		return
	}
	if s.StudentPilot != "" && s.StudentPilot != change.Username {
		writeErr(w, r, store.ErrNotFound)
		return
	}
	var options *store.StudentOptions
	if v := change.Settings; v != nil {
		options, err = v.options()
		if err != nil {
			invalidMember(w, r, "services")
			return
		}
		if len(options.Advisors) > 0 {
			client, err := s.Members.Connect(r.Context())
			if err == nil {
				err = validateSelections(r.Context(), client, *options)
			}
			if err != nil {
				writeMemberError(w, r, err)
				return
			}
		}
	}
	err = s.Store.EditServices(r.Context(), id, actor.SubjectID, change.Version, change.Username, change.Action, options)
	if errors.Is(err, store.ErrStudentOptions) {
		invalidMember(w, r, "services")
		return
	}
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, map[string]any{"accepted": true})
}

func (s *Server) registerStudentSync(m *http.ServeMux) {
	const base = "POST /internal/v1/student-services/"
	m.HandleFunc(base+"claim", s.service("student-sync")(s.claimStudent))
	m.HandleFunc(base+"report", s.service("student-sync")(s.reportStudent))
	m.HandleFunc(base+"projects", s.service("student-sync")(s.syncStudentProjects))
	m.HandleFunc(base+"exchange", s.service("student-sync")(s.syncStudentExchange))
}

func serviceResponse(w http.ResponseWriter, r *http.Request, v any, err error) {
	noStore(w)
	if errors.Is(err, store.ErrStudentOptions) || errors.Is(err, store.ErrConflict) {
		writeErr(w, r, model.NewError(model.CodeConflict, "student service state changed"))
		return
	}
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, v)
}

func (s *Server) claimStudent(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var in struct {
		ID *uuid.UUID `json:"id"`
	}
	if !readRequestObject(w, r, &in) {
		return
	}
	task, err := s.Store.ClaimStudent(r.Context(), in.ID, s.StudentPilot)
	serviceResponse(w, r, map[string]any{"task": task}, err)
}
func (s *Server) reportStudent(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var in store.ServiceReport
	if !readRequestObject(w, r, &in) {
		return
	}
	err := s.Store.ReportServices(r.Context(), in)
	serviceResponse(w, r, map[string]any{"ok": err == nil}, err)
}
func (s *Server) syncStudentExchange(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var in store.ExchangeAction
	if !readRequestObject(w, r, &in) {
		return
	}
	rec, err := s.Store.SyncStudentExchange(r.Context(), in)
	serviceResponse(w, r, map[string]any{"binding": rec}, err)
}

func (s *Server) syncStudentProjects(w http.ResponseWriter, r *http.Request, _ *auth.Identity) {
	var in store.ProjectAction
	if !readRequestObject(w, r, &in) {
		return
	}
	view, err := s.Store.SyncStudentProjects(r.Context(), in)
	serviceResponse(w, r, map[string]any{"view": view}, err)
}
