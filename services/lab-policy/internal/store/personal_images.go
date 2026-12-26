package store

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

type PersonalImageCreateInput struct {
	OwnerID     uuid.UUID
	Name        string
	Pool        model.PoolID
	Source      string
	Reference   string
	SizeBytes   int64
	AllowPublic bool
	Now         time.Time
}

const personalImageCols = `id, owner_id, name, pool, source, reference, size_bytes, status, visibility, offset_bytes,
	chunk_hashes, digest, reason, jupyter, environment, allow_public, image_ref, checks,
	approved_by, approved_at, approved_digest, published_at, revoked_at, created_at, updated_at, xmin::text`

func scanPersonalImage(row pgx.Row) (*model.PersonalImage, error) {
	return readPersonalImage(row, false)
}

func readPersonalImage(row pgx.Row, withOwner bool) (*model.PersonalImage, error) {
	var p model.PersonalImage
	var hashes, checks []byte
	values := []any{&p.ID, &p.OwnerID, &p.Name, &p.Pool, &p.Source, &p.Reference, &p.SizeBytes, &p.Status,
		&p.Visibility, &p.Offset, &hashes, &p.Digest, &p.Reason, &p.Jupyter, &p.Environment, &p.AllowPublic,
		&p.ImageRef, &checks, &p.ApprovedBy, &p.ApprovedAt, &p.ApprovedDigest, &p.PublishedAt, &p.RevokedAt, &p.CreatedAt, &p.UpdatedAt, &p.RowVersion}
	if withOwner {
		values = append(values, &p.OwnerLabel)
	}
	err := row.Scan(values...)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal(hashes, &p.ChunkHashes); err != nil {
		return nil, err
	}
	if err := json.Unmarshal(checks, &p.Checks); err != nil {
		return nil, err
	}
	return &p, nil
}

func (s *PG) CreatePersonalImage(ctx context.Context, in PersonalImageCreateInput) (*model.PersonalImage, error) {
	id := uuid.New()
	status := "uploading"
	if in.Source == "registry" {
		status = "checking"
	}
	return scanPersonalImage(s.pool.QueryRow(ctx, `INSERT INTO personal_images
		(id,owner_id,name,pool,source,reference,size_bytes,status,visibility,offset_bytes,chunk_hashes,digest,reason,
		 jupyter,environment,allow_public,image_ref,checks,created_at,updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,'private',0,'[]','','',false,'',$9,'','[]',$10,$10) RETURNING `+personalImageCols,
		id, in.OwnerID, in.Name, in.Pool, in.Source, in.Reference, in.SizeBytes, status, in.AllowPublic, in.Now))
}

// Discard only an unchanged, newly created image whose storage reservation failed.
func (s *PG) DiscardImageReservation(ctx context.Context, p *model.PersonalImage) error {
	_, err := s.pool.Exec(ctx, `DELETE FROM personal_images WHERE id=$1 AND xmin::text=$2
        AND status IN ('uploading','checking') AND offset_bytes=0 AND digest=''`, p.ID, p.RowVersion)
	return err
}

func (s *PG) GetPersonalImage(ctx context.Context, id uuid.UUID) (*model.PersonalImage, error) {
	return scanPersonalImage(s.pool.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1`, id))
}

func (s *PG) GetPersonalImageForOwner(ctx context.Context, id, owner uuid.UUID) (*model.PersonalImage, error) {
	return scanPersonalImage(s.pool.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1 AND owner_id=$2`, id, owner))
}

// ListPersonalImages resolves owner labels in the same snapshot as the admin
// list. Owner requests never receive another account's name.
func (s *PG) ListPersonalImages(ctx context.Context, owner *uuid.UUID, admin bool) ([]model.PersonalImage, error) {
	if admin {
		const label = `, COALESCE((SELECT COALESCE(NULLIF(s.display_name,''),s.username)
            FROM subjects s WHERE s.coder_user_id=personal_images.owner_id),'')`
		return s.listImages(ctx, true, label+` FROM personal_images`)
	}
	if owner == nil {
		return nil, model.NewError(model.CodeAccessDenied, "missing image owner")
	}
	return s.listImages(ctx, false, ` FROM personal_images WHERE owner_id=$1`, *owner)
}

// WorkspacePersonalImages never loads unrelated private data or an
// administrator's owner labels for student catalog requests.
func (s *PG) WorkspacePersonalImages(ctx context.Context, viewer uuid.UUID) ([]model.PersonalImage, error) {
	return s.listImages(ctx, false, ` FROM personal_images WHERE status='ready' AND (owner_id=$1 OR visibility='public')`, viewer)
}

func (s *PG) ListPendingArtifacts(ctx context.Context) ([]model.PersonalImage, error) {
	return s.listImages(ctx, false, ` FROM personal_images WHERE status IN ('uploading','checking')`)
}

func (s *PG) listImages(ctx context.Context, withOwner bool, tail string, args ...any) ([]model.PersonalImage, error) {
	rows, err := s.pool.Query(ctx, `SELECT `+personalImageCols+tail+` ORDER BY created_at DESC,id`, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.PersonalImage
	for rows.Next() {
		p, err := readPersonalImage(rows, withOwner)
		if err != nil {
			return nil, err
		}
		out = append(out, *p)
	}
	return out, rows.Err()
}

func lockPersonalImage(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.PersonalImage, error) {
	p, err := scanPersonalImage(tx.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1 FOR UPDATE`, id))
	if err == nil && p == nil {
		return nil, model.NewError(model.CodeNotFound, "personal image not found")
	}
	return p, err
}
