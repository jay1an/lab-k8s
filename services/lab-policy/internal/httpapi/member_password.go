package httpapi

import (
	"context"
	"net/http"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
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
	if !members.ValidPassword(input.Password) {
		invalidMember(w, r, "password")
		return
	}
	s.updateMember(w, r, id, input.Username, func(ctx context.Context, m store.Registration, client *members.Client) (any, error) {
		event := model.AuditEvent{Action: "member.password.request", ActorID: id.SubjectID, ResourceType: "member",
			ResourceID: m.RequestID.String(), Decision: "info", NewState: map[string]any{"username": m.Username}}
		if m.Owner != uuid.Nil {
			event.SubjectID = &m.Owner
		}
		if err := s.Store.AppendAudit(ctx, event); err != nil {
			return nil, err
		}
		if err := client.Reset(ctx, target(m), input.Password); err != nil {
			return nil, err
		}
		event.Action = "member.password.reset"
		if err := s.Store.AppendAudit(ctx, event); err != nil {
			return nil, err
		}
		return map[string]bool{"change_required": true}, nil
	})
}
