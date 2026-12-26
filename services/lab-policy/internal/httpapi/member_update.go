package httpapi

import (
	"context"
	"errors"
	"net/http"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/store"
)

type memberUpdate func(context.Context, store.Registration, *members.Client) (any, error)

// Both profile and password changes use the original registration, including
// before a first portal visit. Never look up a write target by username alone.
func (s *Server) updateMember(w http.ResponseWriter, r *http.Request, actor *auth.Identity, username string, apply memberUpdate) {
	request, err := uuid.Parse(r.PathValue("request_id"))
	if err != nil || request == uuid.Nil || !members.ValidUsername(username) {
		invalidMember(w, r, "username")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 20*time.Second)
	defer cancel()
	unlock, err := s.Store.IdempotencyLock(ctx, store.MemberLock(username))
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	defer unlock()
	m, err := s.Store.Registration(ctx, username)
	if errors.Is(err, store.ErrNotFound) || err == nil && (!m.Active || m.RequestID != request || m.Owner == actor.SubjectID || m.Username == actor.SubjectName) {
		err = members.ErrMismatch
	}
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	allowed, err := s.Store.MemberEligible(ctx, m)
	if err != nil || !allowed {
		if err == nil {
			err = members.ErrMismatch
		}
		writeMemberError(w, r, err)
		return
	}
	client, err := s.Members.Connect(ctx)
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	reply, err := apply(ctx, m, client)
	if err != nil {
		writeMemberError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, reply)
}
