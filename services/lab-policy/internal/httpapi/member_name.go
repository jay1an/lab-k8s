package httpapi

import (
	"context"
	"errors"
	"net/http"
	"strings"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/store"
)

var errStaleName = errors.New("stale display name revision")

type memberNameInput struct {
	Username string `json:"username"`
	Name     string `json:"display_name"`
	Revision int64  `json:"name_revision"`
}

func (s *Server) handleMemberName(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if !s.allowMemberWrite(w, r, id) {
		return
	}
	var input memberNameInput
	if !readRequestObject(w, r, &input) {
		return
	}
	input.Name = strings.TrimSpace(input.Name)
	if input.Revision < 1 {
		invalidMember(w, r, "name_revision")
		return
	}
	s.updateMember(w, r, id, input.Username, func(ctx context.Context, m store.Registration, client *members.Client) (any, error) {
		change := store.MemberNameChange{Member: m, Actor: id.SubjectID, Name: input.Name}
		revision, err := s.changeName(ctx, client, change, input.Revision)
		if errors.Is(err, store.ErrConflict) {
			err = errStaleName
		}
		if err != nil {
			return nil, err
		}
		return map[string]any{"display_name": input.Name, "name_revision": revision}, nil
	})
}

// Name changes are idempotent by registration, expected revision and value.
// The server can recover at either boundary without repeating an acknowledged
// directory update or committing a name that was not read back.
func (s *Server) changeName(ctx context.Context, client *members.Client, change store.MemberNameChange, revision int64) (int64, error) {
	m, name := change.Member, change.Name
	account := target(m)
	if !members.ValidCorrection(account, name) {
		return 0, members.ErrName
	}
	if m.PendingName != "" && m.PendingName != name {
		return 0, errStaleName
	}
	if name == m.Name && (m.NameRevision == revision || m.NameRevision == revision+1) {
		if _, err := client.NameCurrent(ctx, account, name, false); err != nil {
			return 0, err
		}
		return m.NameRevision, nil
	}
	if m.NameRevision != revision {
		return 0, errStaleName
	}
	if m.PendingName == "" {
		if _, err := client.NameCurrent(ctx, account, name, false); err != nil {
			return 0, err
		}
		if err := s.Store.RecordNameChange(ctx, change, store.NameRequested); err != nil {
			return 0, err
		}
	}
	if err := client.UpdateName(ctx, account, name); err != nil {
		if errors.Is(err, members.ErrName) {
			if e := s.Store.RecordNameChange(ctx, change, store.NameRejected); e != nil {
				return 0, e
			}
		}
		return 0, err
	}
	if err := s.Store.RecordNameChange(ctx, change, store.NameConfirmed); err != nil {
		return 0, err
	}
	return revision + 1, nil
}
