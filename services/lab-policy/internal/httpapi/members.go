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
	RequestID uuid.UUID          `json:"request_id"`
	Username  string             `json:"username"`
	Name      string             `json:"display_name"`
	Role      string             `json:"role"`
	Profile   string             `json:"profile"`
	Template  *store.TemplateRef `json:"template"`
	Password  string             `json:"password"`
	Access    *studentInput      `json:"services"`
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
	case m.Profile == "custom" && (m.Role != "student" || !m.Template.Valid() || m.Access == nil):
		return "profile"
	case m.Profile != "custom" && m.Template != nil:
		return "profile"
	case m.Profile != "custom" && m.Profile != "none" && (m.Role != "student" || (m.Profile != "starter" && m.Profile != "research")):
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
	if m.Template != nil {
		view["template"] = m.Template
	}
	if !m.Access.Empty() || m.Template != nil {
		view["services"] = m.Access
	}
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
	var students []store.StudentServices
	enabled := s.studentServicesEnabled()
	if s.Members != nil {
		var rows []store.Registration
		var err error
		if enabled {
			rows, students, err = s.Store.MemberRoster(r.Context())
		} else {
			rows, err = s.Store.Registrations(r.Context())
		}
		if err != nil {
			writeMemberError(w, r, err)
			return
		}
		for _, m := range rows {
			entry := memberView(m)
			if m.Active {
				entry["name_revision"] = m.NameRevision
				if m.PendingName != "" {
					entry["pending_display_name"] = m.PendingName
				}
			}
			entries = append(entries, entry)
		}
		if s.StudentEnrollment {
			profiles = store.StudentProfiles()
		}
	}
	result := map[string]any{"enabled": s.Members != nil, "items": entries, "profiles": profiles}
	if enabled {
		result["services"] = s.serviceDirectory(r, students)
	}
	writeJSON(w, http.StatusOK, result)
}

func invalidMember(w http.ResponseWriter, r *http.Request, field string) {
	writeErr(w, r, model.NewError(model.CodeValidationFailed, "invalid account details").WithDetail("reason", field))
}

func writeMemberError(w http.ResponseWriter, r *http.Request, err error) {
	var conflict *model.Error
	switch {
	case errors.As(err, &conflict) && conflict.Code == model.CodeConflict && conflict.Details["reason"] == "template_changed":
		writeErr(w, r, conflict)
	case errors.Is(err, members.ErrTaken), errors.Is(err, store.ErrConflict):
		writeErr(w, r, model.NewError(model.CodeConflict, "account unavailable").WithDetail("reason", "taken"))
	case errors.Is(err, members.ErrMismatch):
		writeErr(w, r, model.NewError(model.CodeConflict, "account identity changed").WithDetail("reason", "changed"))
	case errors.Is(err, store.ErrStudentOptions):
		invalidMember(w, r, "services")
	case errors.Is(err, members.ErrName):
		invalidMember(w, r, "display_name")
	case errors.Is(err, errStaleName):
		writeErr(w, r, model.NewError(model.CodeConflict, "name changed").WithDetail("reason", "name_changed"))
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
	if !readRequestObject(w, r, &input) {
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
		Name: input.Name, Role: input.Role, Profile: input.Profile, Template: input.Template}
	if input.Access != nil {
		options, err := input.Access.options()
		if err != nil {
			invalidMember(w, r, "services")
			return
		}
		m.Access = *options
	}
	ctx, cancel := context.WithTimeout(r.Context(), 25*time.Second)
	defer cancel()
	registered, replay, err := s.createMember(ctx, m, input.Password)
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	view := memberView(registered)
	if replay {
		view["display_name"] = registered.CreationName()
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
	unlock, err := s.Store.IdempotencyLock(ctx, store.MemberLock(request.Username))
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
		// Only new registrations are subject to the correction rules.
		// Previously accepted account requests must remain replayable.
		if request.Name != "" && !members.ValidCorrection(target(request), request.Name) {
			return zero, false, members.ErrName
		}
		if !request.Access.Empty() {
			if !s.studentServicesEnabled() || request.Role != "student" ||
				(s.StudentPilot != "" && s.StudentPilot != request.Username) || (request.Profile == "none" && request.Access.NeedsDisk()) {
				return zero, false, store.ErrStudentOptions
			}
			if err = validateSelections(ctx, client, request.Access); err != nil {
				return zero, false, err
			}
		}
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
func (s *Server) sessionSubject(ctx context.Context, u coder.User, landing bool) (*model.Subject, error) {
	value, tagged := strings.CutPrefix(u.Email, "m-")
	binding, err := uuid.Parse(strings.SplitN(value, "@", 2)[0])
	if !tagged || err != nil || members.Address(binding) != u.Email {
		return s.Store.EnsureSubject(ctx, u.ID, u.Username, "")
	}
	if u.LoginType != "oidc" {
		return nil, model.NewError(model.CodeAccessDenied, "verified member login required")
	}

	// Linked accounts stay usable if new registrations are paused. Only the
	// initial portal identity request may complete a pending registration.
	sub, err := s.Store.LinkedSubject(ctx, binding, u.ID, u.Username)
	if errors.Is(err, store.ErrNotFound) && landing && s.Members != nil {
		err = s.linkFirstVisit(ctx, binding, u)
		if err == nil {
			sub, err = s.Store.LinkedSubject(ctx, binding, u.ID, u.Username)
		}
	}
	if errors.Is(err, store.ErrNotFound) {
		return nil, model.NewError(model.CodeConflict, "registration not complete").WithDetail("reason", "member_pending")
	}
	if errors.Is(err, store.ErrConflict) || errors.Is(err, members.ErrMismatch) {
		return nil, model.NewError(model.CodeConflict, "registration cannot be linked").WithDetail("reason", "member_changed")
	}
	if err != nil {
		return nil, model.NewError(model.CodeUnavailable, "account setup unavailable").WithRetryable()
	}
	return sub, nil
}

// The account may have been disabled or moved out of its original group
// between creation and first entry. Re-check before allocating anything,
// without doing network I/O in the database transaction or on later visits.
func (s *Server) linkFirstVisit(ctx context.Context, binding uuid.UUID, u coder.User) error {
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	m, err := s.Store.Registration(ctx, u.Username)
	if err != nil {
		return err
	}
	if m.Binding != binding || (m.Owner != uuid.Nil && m.Owner != u.ID) {
		return store.ErrConflict
	}
	if m.Owner == u.ID {
		return nil // A parallel request already committed the link.
	}
	if !m.Active {
		return store.ErrNotFound
	}
	client, err := s.Members.Connect(ctx)
	if err != nil {
		return err
	}
	current, err := client.Verify(ctx, target(m))
	if err != nil {
		return err
	}
	if !current.Enabled {
		return members.ErrMismatch
	}
	return s.Store.LinkMember(ctx, binding, u.ID, u.Username, s.StudentEnrollment, s.now())
}
