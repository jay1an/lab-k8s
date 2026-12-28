package store

import (
	"context"
	"errors"
	"strings"
	"time"
	"unicode"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

type HomeIdentity struct {
	OwnerID       uuid.UUID `json:"owner_id"`
	UID           int       `json:"uid"`
	GID           int       `json:"gid"`
	LinuxUsername string    `json:"linux_username"`
	UpdatedAt     time.Time `json:"updated_at"`
}

const homeIdentityFields = `owner_id,uid,gid,linux_username,updated_at`

func scanHomeIdentity(row pgx.Row) (*HomeIdentity, error) {
	var x HomeIdentity
	if err := row.Scan(&x.OwnerID, &x.UID, &x.GID, &x.LinuxUsername, &x.UpdatedAt); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &x, nil
}

func readHomeIdentity(ctx context.Context, db rowReader, owner uuid.UUID) (*HomeIdentity, error) {
	return scanHomeIdentity(db.QueryRow(ctx, `SELECT `+homeIdentityFields+` FROM home_identities WHERE owner_id=$1`, owner))
}

func (s *PG) GetHomeIdentity(ctx context.Context, owner uuid.UUID) (*HomeIdentity, error) {
	return readHomeIdentity(ctx, s.pool, owner)
}

// insertHomeIdentity is shared by trusted imports and the sequence allocator.
// A nil result with no error means occupied. The allocator can try another
// number. An import must refuse it without moving the original binding.
func insertHomeIdentity(ctx context.Context, tx pgx.Tx, owner uuid.UUID, uid, gid int, login string, now time.Time) (*HomeIdentity, error) {
	available, err := storageIdentityAvailable(ctx, tx, owner, uid, gid)
	if err != nil || !available {
		return nil, err
	}
	x, err := scanHomeIdentity(tx.QueryRow(ctx, `INSERT INTO home_identities
		(owner_id,uid,gid,linux_username,created_at,updated_at) VALUES ($1,$2,$3,$4,$5,$5)
		ON CONFLICT DO NOTHING RETURNING `+homeIdentityFields, owner, uid, gid, login, now))
	if errors.Is(err, ErrNotFound) {
		return nil, nil
	}
	return x, err
}

func (s *PG) RegisterHomeIdentity(ctx context.Context, owner uuid.UUID, uid, gid int, username string, now time.Time) (*HomeIdentity, error) {
	if owner == uuid.Nil || !validStorageID(uid) || !validStorageID(gid) || username == "" || strings.ContainsAny(username, "/:") ||
		strings.IndexFunc(username, unicode.IsSpace) >= 0 || strings.IndexFunc(username, unicode.IsControl) >= 0 {
		return nil, model.NewError(model.CodeValidationFailed, "an owner, platform uid/gid and short username are required")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err = lockSubjectTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	x, err := readHomeIdentity(ctx, tx, owner)
	if errors.Is(err, ErrNotFound) {
		x, err = insertHomeIdentity(ctx, tx, owner, uid, gid, username, now)
	}
	if err != nil {
		return nil, err
	}
	if x == nil || x.UID != uid || x.GID != gid || x.LinuxUsername != username {
		return nil, identityConflict()
	}
	return x, tx.Commit(ctx)
}
