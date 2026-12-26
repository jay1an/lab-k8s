package httpapi

import (
	"context"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/model"
)

func (s *Server) handleMemberPassword(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.allowMemberWrite(w, r, id) {
		return
	}
	var input struct {
		Username string `json:"username"`
		Password string `json:"password"`
	}
	if !readRequestObject(w, r, &input) {
		return
	}
	request, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil || request == uuid.Nil || !members.ValidUsername(input.Username) {
		invalidMember(w, r, "username")
		return
	}
	if !members.ValidPassword(input.Password) {
		invalidMember(w, r, "password")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 20*time.Second)
	defer cancel()
	unlock, err := s.Store.IdempotencyLock(ctx, "member:"+input.Username)
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	defer unlock()
	m, err := s.Store.Registration(ctx, input.Username)
	if err != nil || !m.Active || m.RequestID != request || m.Owner == id.SubjectID || m.Username == id.SubjectName {
		writeMemberError(w, r, members.ErrMismatch)
		return
	}
	client, err := s.Members.Connect(ctx)
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	allowed, err := s.Store.ResetEligible(ctx, m)
	if err != nil || !allowed {
		writeMemberError(w, r, members.ErrMismatch)
		return
	}
	event := model.AuditEvent{Action: "member.password.request", ActorID: id.SubjectID, ResourceType: "member",
		ResourceID: m.RequestID.String(), Decision: "info", NewState: map[string]any{"username": m.Username}}
	if m.Owner != uuid.Nil {
		event.SubjectID = &m.Owner
	}
	if err = s.Store.AppendAudit(ctx, event); err != nil {
		writeMemberError(w, r, err)
		return
	}
	if err = client.Reset(ctx, target(m), input.Password); err != nil {
		writeMemberError(w, r, err)
		return
	}
	event.Action = "member.password.reset"
	if err = s.Store.AppendAudit(ctx, event); err != nil {
		writeMemberError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]bool{"change_required": true})
}
