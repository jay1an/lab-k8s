package store

import (
	"context"
	"errors"
	"slices"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/model"
)

// A worker receives the node set at claim time. It cannot replace that set
// later or carry it over to another lease. Owner is local to the worker.
type ImageLease struct {
	ID        uuid.UUID    `json:"id"`
	Action    string       `json:"action"`
	Digest    string       `json:"digest"`
	Pool      model.PoolID `json:"pool"`
	Nodes     []string     `json:"nodes"`
	LeaseID   uuid.UUID    `json:"lease_id"`
	ExpiresAt time.Time    `json:"expires_at"`
	Jupyter   bool         `json:"jupyter"`
	Owner     string       `json:"-"`
}

// All three operations use the same eligibility rule. A job row alone never
// authorizes execution, even if it has not yet reached its expiry time.
const imageJobSource = ` FROM personal_image_jobs j JOIN personal_images p ON p.id=j.image_id
 WHERE j.digest=p.digest AND j.pool=p.pool AND p.visibility='private'
 AND ((j.action='probe' AND p.status='checking' AND p.approved_at IS NULL)
   OR (j.action='prepare' AND p.status IN ('pending','preparing')
       AND p.approved_by IS NOT NULL AND p.approved_at IS NOT NULL AND p.approved_digest=j.digest))`

const activeImageJob = imageJobSource + ` AND j.image_id=$1 AND j.action=$2 AND j.digest=$3
    AND j.lease_id=$4 AND j.status='leased' AND j.lease_until > $5`

func (s *PG) ClaimPersonalImageJob(ctx context.Context, owner string, targets []string, ttl time.Duration, now time.Time) (*ImageLease, error) {
	if strings.TrimSpace(owner) == "" || !validNodeSet(targets) || ttl <= 0 {
		return nil, model.NewError(model.CodeValidationFailed, "invalid image job owner, nodes or duration")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	l := ImageLease{Owner: owner, Nodes: slices.Clone(targets), LeaseID: uuid.New(), ExpiresAt: now.Add(ttl)}
	err = tx.QueryRow(ctx, `SELECT j.image_id,j.action,j.digest,j.pool,p.jupyter`+imageJobSource+`
        AND (j.status='pending' OR (j.status='leased' AND j.lease_until <= $1))
        ORDER BY j.created_at,j.image_id FOR UPDATE OF p,j SKIP LOCKED LIMIT 1`, now).
		Scan(&l.ID, &l.Action, &l.Digest, &l.Pool, &l.Jupyter)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if !model.ValidImageDigest(l.Digest) {
		return nil, artifact.ErrResponse
	}
	_, err = tx.Exec(ctx, `UPDATE personal_image_jobs SET status='leased',lease_owner=$2,
        lease_id=$3,lease_until=$4,nodes=$5,updated_at=$6 WHERE image_id=$1`, l.ID, owner, l.LeaseID, l.ExpiresAt, l.Nodes, now)
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return &l, nil
}

func (s *PG) GetPersonalImageJob(ctx context.Context, imageID uuid.UUID, action, digest, leaseID string, now time.Time) (*ImageLease, error) {
	inactive := model.NewError(model.CodeNotFound, "personal image job lease is not current")
	key, err := uuid.Parse(leaseID)
	if err != nil || key.String() != leaseID || !model.ValidImageDigest(digest) {
		return nil, inactive
	}
	l := ImageLease{ID: imageID, Action: action, Digest: digest, LeaseID: key}
	err = s.pool.QueryRow(ctx, `SELECT j.pool,j.nodes,j.lease_until,p.jupyter`+activeImageJob,
		imageID, action, digest, key, now).Scan(&l.Pool, &l.Nodes, &l.ExpiresAt, &l.Jupyter)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, inactive
	}
	if err != nil {
		return nil, err
	}
	if !validNodeSet(l.Nodes) {
		return nil, inactive
	}
	return &l, nil
}

func validNodeSet(nodes []string) bool {
	if len(nodes) == 0 {
		return false
	}
	seen := make(map[string]bool, len(nodes))
	for _, n := range nodes {
		if n == "" || strings.TrimSpace(n) != n || seen[n] {
			return false
		}
		seen[n] = true
	}
	return true
}

func sameNodeSet(a, b []string) bool {
	if len(a) != len(b) || !validNodeSet(a) || !validNodeSet(b) {
		return false
	}
	left, right := slices.Clone(a), slices.Clone(b)
	slices.Sort(left)
	slices.Sort(right)
	return slices.Equal(left, right)
}

// ImageJobResult contains only the fields a worker may write. The worker
// checks the external executor's ID, digest and lease before passing it here.
type ImageJobResult struct {
	OK       bool                       `json:"ok"`
	Checks   []model.PersonalImageCheck `json:"checks"`
	ImageRef string                     `json:"image_ref"`
	Jupyter  bool                       `json:"jupyter"`
	Nodes    []string                   `json:"nodes"`
	Reason   string                     `json:"reason"`
}

// CommitPersonalImageJob accepts a result exactly once. Stale leases and
// incomplete evidence leave both records untouched for the next worker.
func (s *PG) CommitPersonalImageJob(ctx context.Context, l ImageLease, result ImageJobResult, now time.Time) (bool, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return false, err
	}
	defer tx.Rollback(ctx)
	// All state changes acquire locks in the same order: image, then job.
	if _, err = lockPersonalImage(ctx, tx, l.ID); err != nil {
		return false, err
	}
	var target []string
	err = tx.QueryRow(ctx, `SELECT j.nodes`+activeImageJob+` AND j.lease_owner=$6 AND j.pool=$7 FOR UPDATE OF j`,
		l.ID, l.Action, l.Digest, l.LeaseID, now, l.Owner, l.Pool).Scan(&target)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if !sameNodeSet(l.Nodes, target) {
		return false, nil
	}
	jobStatus, status := "failed", "failed"
	if result.OK {
		jobStatus = "completed"
		switch l.Action {
		case "probe":
			if !model.ImageChecksPassed(result.Checks) {
				return false, nil
			}
			status = "pending"
		case "prepare":
			if !sameNodeSet(result.Nodes, target) || result.ImageRef != "lab.local/personal@"+l.Digest {
				return false, nil
			}
			status = "ready"
		}
	}
	if l.Action == "probe" {
		if result.Checks == nil {
			result.Checks = []model.PersonalImageCheck{}
		}
		_, err = tx.Exec(ctx, `UPDATE personal_images SET status=$2,reason=$3,updated_at=$4,
            checks=$5,jupyter=$6 WHERE id=$1`, l.ID, status, result.Reason, now, result.Checks, result.OK && result.Jupyter)
	} else {
		// Preparation must not replace the checks or Jupyter support
		// previously verified by the probe and accepted by the reviewer.
		environment, ref := "", ""
		if result.OK {
			environment = model.PersonalEnvironment(l.ID)
			ref = result.ImageRef
		}
		_, err = tx.Exec(ctx, `UPDATE personal_images SET status=$2,reason=$3,updated_at=$4,
            environment=$5,image_ref=$6 WHERE id=$1`, l.ID, status, result.Reason, now, environment, ref)
	}
	if err != nil {
		return false, err
	}
	_, err = tx.Exec(ctx, `UPDATE personal_image_jobs SET status=$2,lease_owner='',lease_id=NULL,
        lease_until=NULL,updated_at=$3 WHERE image_id=$1`, l.ID, jobStatus, now)
	if err != nil {
		return false, err
	}
	if err := tx.Commit(ctx); err != nil {
		return false, err
	}
	return true, nil
}
