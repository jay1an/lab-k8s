package store

import (
	"context"
	"slices"
	"time"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/model"
)

// RecordArtifact is used for both browser and background refreshes. The HTTP
// call finishes before we acquire a database connection or lock. Compare the
// version read before that call, even when the status string is unchanged.
func (s *PG) RecordArtifact(ctx context.Context, seen *model.PersonalImage, r artifact.Receipt, now time.Time) (*model.PersonalImage, error) {
	return s.applyArtifact(ctx, seen, r, false, now)
}

// RetryArtifact is the only storage transition out of failed. Both static
// rechecks and new runtime probes require a fresh review before publication.
func (s *PG) RetryArtifact(ctx context.Context, seen *model.PersonalImage, r artifact.Receipt, now time.Time) (*model.PersonalImage, error) {
	return s.applyArtifact(ctx, seen, r, true, now)
}

func imageChanged() error {
	return model.NewError(model.CodeConflict, "personal image changed concurrently")
}

func (s *PG) applyArtifact(ctx context.Context, seen *model.PersonalImage, r artifact.Receipt, retry bool, now time.Time) (*model.PersonalImage, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	p, err := lockPersonalImage(ctx, tx, seen.ID)
	if err != nil {
		return nil, err
	}
	if p.RowVersion != seen.RowVersion {
		if retry {
			return nil, imageChanged()
		}
		return p, nil
	}
	if retry {
		if p.Status != "failed" || (r.Status != "verified" && r.Status != "checking") {
			return nil, imageChanged()
		}
	} else if !artifact.CanPoll(p) {
		return p, nil
	}
	if err := r.Validate(p); err != nil {
		return nil, err
	}

	status, reason := r.Status, r.Reason
	if status == "verified" {
		// Static verification is not an approval. A probe owns the next step.
		status, reason = "checking", ""
	}
	hashes := r.ChunkHashes
	if hashes == nil {
		hashes = p.ChunkHashes
	}
	checks := r.Checks
	if checks == nil {
		checks = []model.PersonalImageCheck{}
	}
	if hashes == nil {
		hashes = []string{}
	}
	jupyter := r.Status == "verified" && r.Jupyter
	changed := retry || p.Status != status || p.Reason != reason || p.Digest != r.Digest ||
		p.SizeBytes != r.SizeBytes || p.Offset != r.Offset || p.Jupyter != jupyter ||
		!slices.Equal(p.ChunkHashes, hashes) || !slices.Equal(p.Checks, checks)
	if changed {
		p, err = scanPersonalImage(tx.QueryRow(ctx, `UPDATE personal_images SET
            status=$2,reason=$3,digest=$4,size_bytes=$5,offset_bytes=$6,
            chunk_hashes=$7,checks=$8,jupyter=$9,updated_at=$10,
            revoked_at=CASE WHEN $2='revoked' THEN $10::timestamptz ELSE NULL END,
            allow_public=CASE WHEN $11 THEN false ELSE allow_public END,
            visibility='private',approved_at=NULL,approved_by=NULL,approved_digest='',
            published_at=NULL,environment='',image_ref=''
            WHERE id=$1 RETURNING `+personalImageCols,
			p.ID, status, reason, r.Digest, r.SizeBytes, r.Offset, hashes, checks, jupyter, now, retry))
		if err != nil {
			return nil, err
		}
	}
	switch r.Status {
	case "verified":
		err = queuePersonalJob(ctx, tx, p, "probe", now)
	case "revoked", "failed":
		err = retirePersonalJob(ctx, tx, p.ID, now)
	}
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return p, nil
}

// AppendImageChunk advances exactly one contiguous chunk. A replay, gap or
// stale version must reconcile the authoritative receipt before reporting
// progress. The caller cannot invent hashes for skipped chunks.
func (s *PG) AppendImageChunk(ctx context.Context, p *model.PersonalImage, start, end int64, hash string, now time.Time) (bool, error) {
	if start != p.Offset || start < 0 || end <= start || end > p.SizeBytes || end-start > artifact.ChunkBytes ||
		(end != p.SizeBytes && end-start != artifact.ChunkBytes) || !artifact.ValidChunkHash(hash) {
		return false, nil
	}
	tag, err := s.pool.Exec(ctx, `UPDATE personal_images SET offset_bytes=$3,
        chunk_hashes=chunk_hashes || jsonb_build_array($4::text),updated_at=$5
        WHERE id=$1 AND xmin::text=$2 AND status='uploading' AND source='upload'
        AND offset_bytes=$6 AND size_bytes >= $3`, p.ID, p.RowVersion, end, hash, now, start)
	return tag.RowsAffected() == 1, err
}

// All writers lock the image first and the job second. Identical polls must
// never reset a live lease. A retry replaces only a finished job.
func queuePersonalJob(ctx context.Context, tx pgx.Tx, p *model.PersonalImage, action string, now time.Time) error {
	tag, err := tx.Exec(ctx, `INSERT INTO personal_image_jobs
        (image_id,action,digest,pool,status,created_at,updated_at)
        VALUES ($1,$2,$3,$4,'pending',$5,$5)
        ON CONFLICT (image_id) DO UPDATE SET action=EXCLUDED.action,
            digest=EXCLUDED.digest,pool=EXCLUDED.pool,status='pending',nodes='[]',
            lease_owner='',lease_id=NULL,lease_until=NULL,updated_at=EXCLUDED.updated_at
        WHERE personal_image_jobs.status IN ('completed','failed','revoked')`,
		p.ID, action, p.Digest, p.Pool, now)
	if err != nil || tag.RowsAffected() == 1 {
		return err
	}
	var same bool
	err = tx.QueryRow(ctx, `SELECT action=$2 AND digest=$3 AND pool=$4 AND status IN ('pending','leased')
        FROM personal_image_jobs WHERE image_id=$1`, p.ID, action, p.Digest, p.Pool).Scan(&same)
	if err != nil {
		return err
	}
	if !same {
		return imageChanged()
	}
	return nil
}
