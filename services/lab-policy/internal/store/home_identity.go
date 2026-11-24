package store

import (
	"context"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

type HomeIdentity struct {
	OwnerID       uuid.UUID `json:"owner_id"`
	UID           int       `json:"uid"`
	GID           int       `json:"gid"`
	LinuxUsername string    `json:"linux_username"`
	UpdatedAt     time.Time `json:"updated_at"`
}

func (s *PG) RegisterHomeIdentity(ctx context.Context, owner uuid.UUID, uid, gid int, username string, now time.Time) (*HomeIdentity, error) {
	if uid < 10000 || gid < 10000 || uid == 65534 || gid == 65534 || username == "" {
		return nil, model.NewError(model.CodeValidationFailed, "a platform uid/gid and short username are required")
	}
	var x HomeIdentity
	err := s.pool.QueryRow(ctx, `SELECT owner_id,uid,gid,linux_username,updated_at FROM home_identities WHERE owner_id=$1`, owner).
		Scan(&x.OwnerID, &x.UID, &x.GID, &x.LinuxUsername, &x.UpdatedAt)
	if err == nil {
		if x.UID != uid || x.GID != gid || x.LinuxUsername != username {
			return nil, model.NewError(model.CodeConflict, "the Home POSIX identity is already registered with different values")
		}
		return &x, nil
	}
	if _, err := s.pool.Exec(ctx, `INSERT INTO home_identities (owner_id,uid,gid,linux_username,updated_at)
		VALUES ($1,$2,$3,$4,$5)`, owner, uid, gid, username, now); err != nil {
		return nil, err
	}
	if err := s.pool.QueryRow(ctx, `SELECT owner_id,uid,gid,linux_username,updated_at FROM home_identities WHERE owner_id=$1`, owner).
		Scan(&x.OwnerID, &x.UID, &x.GID, &x.LinuxUsername, &x.UpdatedAt); err != nil {
		return nil, err
	}
	return &x, nil
}

func (s *PG) GetHomeIdentity(ctx context.Context, owner uuid.UUID) (*HomeIdentity, error) {
	var x HomeIdentity
	if err := s.pool.QueryRow(ctx, `SELECT owner_id,uid,gid,linux_username,updated_at FROM home_identities WHERE owner_id=$1`, owner).
		Scan(&x.OwnerID, &x.UID, &x.GID, &x.LinuxUsername, &x.UpdatedAt); err != nil {
		return nil, err
	}
	return &x, nil
}
