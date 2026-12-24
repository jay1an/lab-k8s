package httpapi

import (
	"context"
	"errors"
	"net/http"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type memberInput struct {
	RequestID uuid.UUID `json:"request_id"`
	Username  string    `json:"username"`
	Name      string    `json:"display_name"`
	Role      string    `json:"role"`
	Profile   string    `json:"profile"`
	Password  string    `json:"password"`
}

func (m memberInput) invalid() string {
	switch {
	case m.RequestID == uuid.Nil:
		return "request_id"
	case !members.ValidUsername(m.Username):
		return "username"
	case !members.ValidPassword(m.Password):
		return "password"
	case !members.ValidName(m.Name):
		return "display_name"
	case m.Role != "student" && m.Role != "teacher":
		return "role"
	case m.Profile != "none" && (m.Role != "student" || (m.Profile != "starter" && m.Profile != "research")):
		return "profile"
	}
	return ""
}

func memberView(m store.Registration) map[string]any {
	stage := "incomplete"
	if m.Active {
		stage = "waiting"
	}
	view := map[string]any{"request_id": m.RequestID, "username": m.Username, "display_name": m.Name,
		"role": m.Role, "profile": m.Profile, "stage": stage}
	if m.Owner != uuid.Nil {
		view["stage"] = "linked"
		view["coder_user_id"] = m.Owner
	}
	return view
}

func (s *Server) handleMembers(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.requireAdmin(w, r, id) {
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	entries := []map[string]any{}
	profiles := []store.StudentProfile{}
	if s.Members != nil {
		rows, err := s.Store.Registrations(r.Context())
		if err != nil {
			writeMemberError(w, r, err)
			return
		}
		for _, m := range rows {
			entries = append(entries, memberView(m))
		}
		if s.StudentEnrollment {
			profiles = store.StudentProfiles()
		}
	}
	writeJSON(w, http.StatusOK, map[string]any{"enabled": s.Members != nil, "items": entries, "profiles": profiles})
}

func invalidMember(w http.ResponseWriter, r *http.Request, field string) {
	writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid account details").WithDetail("reason", field))
}

func writeMemberError(w http.ResponseWriter, r *http.Request, err error) {
	switch {
	case errors.Is(err, members.ErrTaken), errors.Is(err, store.ErrConflict):
		writeErr(w, r, model.NewError(model.CodeConflict, "account unavailable").WithDetail("reason", "taken"))
	case errors.Is(err, members.ErrMismatch):
		writeErr(w, r, model.NewError(model.CodeConflict, "account identity changed").WithDetail("reason", "changed"))
	case errors.Is(err, members.ErrPassword):
		invalidMember(w, r, "password")
	default:
		writeErr(w, r, model.NewError(model.CodeUnavailable, "member service unavailable").WithDetail("reason", "provisioning").WithRetryable())
	}
}

func (s *Server) allowMemberWrite(w http.ResponseWriter, r *http.Request, id *auth.Identity) bool {
	if !s.requireAdmin(w, r, id) {
		return false
	}
	if s.Members == nil {
		writeErr(w, r, model.NewError(model.CodeConflict, "member registration disabled").WithDetail("reason", "disabled"))
		return false
	}
	return true
}

func (s *Server) handleCreateMember(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.allowMemberWrite(w, r, id) {
		return
	}
	var input memberInput
	if !readAdminObject(w, r, &input) {
		return
	}
	input.Name = strings.TrimSpace(input.Name)
	if field := input.invalid(); field != "" {
		invalidMember(w, r, field)
		return
	}
	if !s.StudentEnrollment && input.Profile != "none" {
		invalidMember(w, r, "profile")
		return
	}
	m := store.Registration{RequestID: input.RequestID, Actor: id.SubjectID, Username: input.Username,
		Name: input.Name, Role: input.Role, Profile: input.Profile}
	ctx, cancel := context.WithTimeout(r.Context(), 25*time.Second)
	defer cancel()
	registered, replay, err := s.createMember(ctx, m, input.Password)
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	view := memberView(registered)
	if replay {
		view["replayed"] = true
		writeJSON(w, http.StatusOK, view)
		return
	}
	writeJSON(w, http.StatusCreated, view)
}

func target(m store.Registration) members.Target {
	return members.Target{ID: m.IDP, Username: m.Username, Binding: m.Binding, Name: m.Name, Role: m.Role}
}

type accountDirectory interface {
	AccountExists(context.Context, string) (bool, error)
}

// The external write is split at a disabled identity. A timeout after
// activation is reconciled by reading that exact identity, never by changing
// the password of an already enabled user.
func (s *Server) createMember(ctx context.Context, request store.Registration, password string) (store.Registration, bool, error) {
	var zero store.Registration
	unlock, err := s.Store.IdempotencyLock(ctx, "member:"+request.Username)
	if err != nil {
		return zero, false, err
	}
	defer unlock()
	m, err := s.Store.Registration(ctx, request.Username)
	fresh := errors.Is(err, store.ErrNotFound)
	if !fresh {
		if err != nil {
			return zero, false, err
		}
		if !request.SameRequest(m) {
			return zero, false, members.ErrTaken
		}
		if m.Active {
			return m, true, nil
		}
	}
	client, err := s.Members.Connect(ctx)
	if err != nil {
		return zero, false, err
	}
	if fresh {
		if err := client.Available(ctx, request.Username); err != nil {
			return zero, false, err
		}
		lookup, ok := s.Coder.(accountDirectory)
		if !ok {
			return zero, false, members.ErrDirectory
		}
		taken, err := lookup.AccountExists(ctx, request.Username)
		if err != nil {
			return zero, false, err
		}
		if taken {
			return zero, false, members.ErrTaken
		}
		m, err = s.Store.NewRegistration(ctx, request)
		if err != nil {
			return zero, false, err
		}
	}
	profile, err := client.Stage(ctx, target(m))
	if err != nil {
		return zero, false, err
	}
	if m.IDP == uuid.Nil {
		if profile.Enabled {
			return zero, false, members.ErrMismatch
		}
		if err = s.Store.RecordDirectoryID(ctx, m.RequestID, profile.ID); err != nil {
			return zero, false, err
		}
		m.IDP = profile.ID
	}
	if !profile.Enabled {
		if err := client.Activate(ctx, target(m), password); err != nil {
			return zero, false, err
		}
	}
	if err = s.Store.ActivateRegistration(ctx, m, request.Actor); err != nil {
		return zero, false, err
	}
	m.Active = true
	return m, profile.Enabled, nil
}

// Only the official session response supplies the association. A matching
// name alone can never bind a student quota or personal disk.
func (s *Server) linkRegistration(ctx context.Context, u coder.User) error {
	value, ok := strings.CutPrefix(u.Email, "m-")
	if !ok {
		return nil
	}
	binding, err := uuid.Parse(strings.SplitN(value, "@", 2)[0])
	if err != nil || members.Address(binding) != u.Email {
		return nil
	}
	if u.LoginType != "oidc" {
		return model.NewError(model.CodeAccessDenied, "verified member login required")
	}
	err = s.Store.LinkMember(ctx, binding, u.ID, u.Username, s.StudentEnrollment, s.now())
	if errors.Is(err, store.ErrConflict) {
		return model.NewError(model.CodeConflict, "registration cannot be linked").WithDetail("reason", "changed")
	}
	if err != nil {
		return model.NewError(model.CodeUnavailable, "account setup unavailable").WithRetryable()
	}
	return nil
}

func (s *Server) academicLabel(ctx context.Context, owner uuid.UUID) string {
	if result := academicRole("/etc/lab-academic", owner); result != "" {
		return result
	}
	if s.Members != nil {
		result, _ := s.Store.RegisteredRole(ctx, owner)
		return result
	}
	return ""
}
