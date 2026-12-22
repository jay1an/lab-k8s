package store

import (
	"context"
	"encoding/json"
	"errors"
	"regexp"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

var personalDigest = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)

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
	approved_by, approved_at, published_at, revoked_at, created_at, updated_at`

func scanPersonalImage(row pgx.Row) (*model.PersonalImage, error) {
	var p model.PersonalImage
	var hashes, checks []byte
	err := row.Scan(&p.ID, &p.OwnerID, &p.Name, &p.Pool, &p.Source, &p.Reference, &p.SizeBytes, &p.Status,
		&p.Visibility, &p.Offset, &hashes, &p.Digest, &p.Reason, &p.Jupyter, &p.Environment, &p.AllowPublic,
		&p.ImageRef, &checks, &p.ApprovedBy, &p.ApprovedAt, &p.PublishedAt, &p.RevokedAt, &p.CreatedAt, &p.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	_ = json.Unmarshal(hashes, &p.ChunkHashes)
	_ = json.Unmarshal(checks, &p.Checks)
	return &p, nil
}

func (s *PG) CreatePersonalImage(ctx context.Context, in PersonalImageCreateInput) (*model.PersonalImage, error) {
	id := uuid.New()
	status := "uploading"
	if in.Source == "registry" {
		status = "checking"
	}
	_, err := s.pool.Exec(ctx, `INSERT INTO personal_images
		(id,owner_id,name,pool,source,reference,size_bytes,status,visibility,offset_bytes,chunk_hashes,digest,reason,
		 jupyter,environment,allow_public,image_ref,checks,created_at,updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,'private',0,'[]','','',false,'',$9,'','[]',$10,$10)`,
		id, in.OwnerID, in.Name, in.Pool, in.Source, in.Reference, in.SizeBytes, status, in.AllowPublic, in.Now)
	if err != nil {
		return nil, err
	}
	return s.GetPersonalImage(ctx, id)
}

func (s *PG) DeletePersonalImage(ctx context.Context, id uuid.UUID) error {
	_, err := s.pool.Exec(ctx, `DELETE FROM personal_images WHERE id=$1`, id)
	return err
}

func (s *PG) GetPersonalImage(ctx context.Context, id uuid.UUID) (*model.PersonalImage, error) {
	return scanPersonalImage(s.pool.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1`, id))
}

func (s *PG) GetPersonalImageForOwner(ctx context.Context, id, owner uuid.UUID) (*model.PersonalImage, error) {
	return scanPersonalImage(s.pool.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1 AND owner_id=$2`, id, owner))
}

func (s *PG) ListPersonalImages(ctx context.Context, owner *uuid.UUID, admin bool) ([]model.PersonalImage, error) {
	q := `SELECT ` + personalImageCols + ` FROM personal_images`
	args := []any{}
	if !admin {
		q += ` WHERE owner_id=$1`
		args = append(args, *owner)
	} else {
		q += ` WHERE true`
	}
	q += ` ORDER BY created_at DESC`
	rows, err := s.pool.Query(ctx, q, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.PersonalImage
	for rows.Next() {
		p, err := scanPersonalImage(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, *p)
	}
	return out, rows.Err()
}

func (s *PG) UpdatePersonalImageIf(ctx context.Context, id uuid.UUID, expected string, fields map[string]any) (bool, error) {
	if len(fields) == 0 {
		return true, nil
	}
	newStatus := expected
	if v, ok := fields["status"].(string); ok {
		newStatus = v
	}
	sets := "status=$3"
	vals := []any{id, expected, newStatus}
	i := 4
	for k, v := range fields {
		if k == "status" {
			continue
		}
		sets += "," + k + "=$" + itoa(i)
		vals = append(vals, v)
		i++
	}
	tag, err := s.pool.Exec(ctx, `UPDATE personal_images SET `+sets+` WHERE id=$1 AND status=$2`, vals...)
	if err != nil {
		return false, err
	}
	return tag.RowsAffected() == 1, nil
}

func (s *PG) UpdatePersonalImage(ctx context.Context, id uuid.UUID, fields map[string]any) error {
	if len(fields) == 0 {
		return nil
	}
	sets := ""
	vals := []any{id}
	i := 2
	for k, v := range fields {
		if sets != "" {
			sets += ","
		}
		sets += k + "=$" + itoa(i)
		vals = append(vals, v)
		i++
	}
	_, err := s.pool.Exec(ctx, `UPDATE personal_images SET `+sets+` WHERE id=$1`, vals...)
	return err
}

func itoa(i int) string {
	if i == 0 {
		return "0"
	}
	var b [20]byte
	n := len(b)
	for i > 0 {
		n--
		b[n] = byte('0' + i%10)
		i /= 10
	}
	return string(b[n:])
}

// ClaimPersonalImageJob atomically returns the next probe/prepare lease for
// an eligible image. A leased job remains recoverable until lease_until.
func (s *PG) ClaimPersonalImageJob(ctx context.Context, owner string, ttl time.Duration, now time.Time) (map[string]any, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var imageID uuid.UUID
	var action, digest, pool string
	err = tx.QueryRow(ctx, `SELECT j.image_id, j.action, j.digest, j.pool FROM personal_image_jobs j
		WHERE (j.status='pending' OR (j.status='leased' AND j.lease_until < $1))
		ORDER BY j.created_at FOR UPDATE SKIP LOCKED LIMIT 1`, now).Scan(&imageID, &action, &digest, &pool)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	until := now.Add(ttl)
	leaseID := uuid.New()
	_, err = tx.Exec(ctx, `UPDATE personal_image_jobs SET status='leased',lease_owner=$2,lease_id=$3,lease_until=$4,updated_at=$1 WHERE image_id=$5`, now, owner, leaseID, until, imageID)
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return map[string]any{"id": imageID.String(), "action": action, "digest": digest, "pool": pool, "lease_id": leaseID.String(), "expires_at": until}, nil
}

func validNodeSet(nodes []string) bool {
	if len(nodes) == 0 {
		return false
	}
	seen := map[string]bool{}
	for _, n := range nodes {
		if strings.TrimSpace(n) == "" || seen[n] {
			return false
		}
		seen[n] = true
	}
	return true
}

func sameNodeSet(a, b []string) bool {
	if len(a) != len(b) || len(a) == 0 || !validNodeSet(a) || !validNodeSet(b) {
		return false
	}
	seen := map[string]bool{}
	for _, n := range a {
		seen[n] = true
	}
	for _, n := range b {
		if !seen[n] {
			return false
		}
	}
	return true
}

// SetPersonalImageJobNodes is retained as a compatibility helper for isolated
// setup/tests; it only updates a currently live, unexpired lease and never an
// expired/old worker. Production workers use the lease-bound variant below.
func (s *PG) SetPersonalImageJobNodes(ctx context.Context, imageID uuid.UUID, nodes []string, now time.Time) error {
	if !validNodeSet(nodes) {
		return model.NewError(model.CodeValidationFailed, "personal image node set must be non-empty and unique")
	}
	b, _ := json.Marshal(nodes)
	tag, err := s.pool.Exec(ctx, `UPDATE personal_image_jobs SET nodes=$2,updated_at=$3 WHERE image_id=$1 AND status='leased' AND lease_until > $3`, imageID, b, now)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return model.NewError(model.CodeConflict, "personal image lease is not current")
	}
	return nil
}

func (s *PG) SetPersonalImageJobNodesForLease(ctx context.Context, imageID uuid.UUID, owner string, leaseID uuid.UUID, action, digest string, nodes []string, now time.Time) error {
	if !validNodeSet(nodes) {
		return model.NewError(model.CodeValidationFailed, "personal image node set must be non-empty and unique")
	}
	b, _ := json.Marshal(nodes)
	tag, err := s.pool.Exec(ctx, `UPDATE personal_image_jobs SET nodes=$2,updated_at=$3 WHERE image_id=$1 AND action=$4 AND digest=$5 AND status='leased' AND lease_owner=$6 AND lease_id=$7 AND lease_until > $3`, imageID, b, now, action, digest, owner, leaseID)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return model.NewError(model.CodeConflict, "personal image lease is not current")
	}
	return nil
}

func (s *PG) CompletePersonalImageJob(ctx context.Context, imageID uuid.UUID, leaseOwner string, leaseID uuid.UUID, status, digest string, nodes []string, now time.Time) error {
	tag, err := s.pool.Exec(ctx, `UPDATE personal_image_jobs SET status=$2,lease_owner='',lease_id=NULL,lease_until=NULL,updated_at=$3 WHERE image_id=$1 AND lease_owner=$4 AND lease_id=$5 AND status='leased' AND lease_until > $3`, imageID, status, now, leaseOwner, leaseID)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return model.NewError(model.CodeConflict, "personal image job lease is not current")
	}
	if nodes != nil {
		b, _ := json.Marshal(nodes)
		_, _ = s.pool.Exec(ctx, `UPDATE personal_image_jobs SET nodes=$2 WHERE image_id=$1`, imageID, b)
	}
	return nil
}

// EnsureProbeJob creates a probe job for a verified W3 artifact if none exists.
func (s *PG) EnsureProbeJob(ctx context.Context, imageID uuid.UUID, digest string, pool model.PoolID, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO personal_image_jobs (image_id,action,digest,pool,status,created_at,updated_at)
		VALUES ($1,'probe',$2,$3,'pending',$4,$4)
		ON CONFLICT (image_id) DO UPDATE SET action='probe',digest=EXCLUDED.digest,pool=EXCLUDED.pool,status='pending',lease_owner='',lease_id=NULL,lease_until=NULL,updated_at=EXCLUDED.updated_at WHERE personal_image_jobs.action <> 'probe' OR personal_image_jobs.status IN ('completed','failed','revoked')`, imageID, digest, pool, now)
	return err
}

func (s *PG) EnsurePrepareJob(ctx context.Context, imageID uuid.UUID, digest string, pool model.PoolID, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO personal_image_jobs (image_id,action,digest,pool,status,created_at,updated_at)
		VALUES ($1,'prepare',$2,$3,'pending',$4,$4)
		ON CONFLICT (image_id) DO UPDATE SET action='prepare',digest=EXCLUDED.digest,status='pending',lease_owner='',lease_id=NULL,lease_until=NULL,updated_at=EXCLUDED.updated_at`, imageID, digest, pool, now)
	return err
}

func (s *PG) GetPersonalImageJob(ctx context.Context, imageID uuid.UUID, action, digest, leaseID string, now time.Time) (map[string]any, error) {
	var nodes []byte
	var pool string
	var until *time.Time
	var lease uuid.UUID
	var jupyter bool
	err := s.pool.QueryRow(ctx, `SELECT j.action,j.digest,j.pool,j.nodes,j.lease_until,j.lease_id,p.jupyter FROM personal_image_jobs j
		JOIN personal_images p ON p.id=j.image_id
		WHERE j.image_id=$1 AND j.action=$2 AND j.digest=$3 AND j.lease_id::text=$4 AND j.status='leased' AND j.lease_until > $5
			AND ((j.action='probe' AND p.status='checking') OR (j.action='prepare' AND p.approved_at IS NOT NULL AND p.status IN ('pending','preparing')))`, imageID, action, digest, leaseID, now).
		Scan(&action, &digest, &pool, &nodes, &until, &lease, &jupyter)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, model.NewError(model.CodeNotFound, "personal image job lease is not current")
	}
	if err != nil {
		return nil, err
	}
	var names []string
	_ = json.Unmarshal(nodes, &names)
	return map[string]any{"id": imageID.String(), "action": action, "digest": digest, "pool": pool, "nodes": names, "lease_id": lease.String(), "jupyter": jupyter, "expires_at": until}, nil
}

// ApprovePersonalImage atomically records the first approval and enqueues the
// single prepare job. Repeating the same approval is idempotent; it never
// replaces the approver or resets a live lease.
func (s *PG) ApprovePersonalImage(ctx context.Context, imageID, actor uuid.UUID, digest, reason string, now time.Time) (*model.PersonalImage, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	p, err := scanPersonalImage(tx.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1 FOR UPDATE`, imageID))
	if err != nil {
		return nil, err
	}
	if p == nil {
		return nil, model.NewError(model.CodeNotFound, "personal image not found")
	}
	if p.Status != "pending" {
		return nil, model.NewError(model.CodeConflict, "personal image is not pending approval")
	}
	if !personalDigest.MatchString(digest) || p.Digest == "" || p.Digest != digest {
		return nil, model.NewError(model.CodeConflict, "personal image digest does not match")
	}
	if p.Visibility != "private" {
		return nil, model.NewError(model.CodeConflict, "approval is private only")
	}
	if p.ApprovedAt != nil {
		// Same immutable digest is an idempotent replay. Do not replace the
		// original approver, time, reason or the queued/leased prepare job.
		return p, nil
	}
	if len(p.Checks) == 0 {
		return nil, model.NewError(model.CodeConflict, "personal image has no passing checks")
	}
	for _, c := range p.Checks {
		if !c.OK {
			return nil, model.NewError(model.CodeConflict, "personal image checks are not all passing")
		}
	}
	if _, err := tx.Exec(ctx, `UPDATE personal_images SET approved_by=$2,approved_at=$3,approved_digest=$4,reason=$5,updated_at=$3 WHERE id=$1`, imageID, actor, now, digest, reason); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO personal_image_jobs (image_id,action,digest,pool,status,created_at,updated_at)
		VALUES ($1,'prepare',$2,$3,'pending',$4,$4)
		ON CONFLICT (image_id) DO UPDATE SET action='prepare',digest=EXCLUDED.digest,pool=EXCLUDED.pool,status='pending',lease_owner='',lease_id=NULL,lease_until=NULL,updated_at=EXCLUDED.updated_at`, imageID, digest, p.Pool, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetPersonalImage(ctx, imageID)
}

// CommitPersonalImageJob atomically validates the live lease, owner, action,
// digest, stage/approval, and exact target node set, then updates image and job
// together. It returns false when the lease was lost/revoked or validation
// failed; callers must not report success in that case.
func (s *PG) CommitPersonalImageJob(ctx context.Context, imageID uuid.UUID, owner string, leaseID uuid.UUID, action, digest string, ok bool, checks []model.PersonalImageCheck, imageRef string, resultJupyter bool, nodes []string, targetNodes []string, reason string, now time.Time) (bool, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return false, err
	}
	defer tx.Rollback(ctx)
	var jAction, jDigest, jOwner, jStatus, pStatus, jPool, pDigest, pPool string
	var jLease uuid.UUID
	var jUntil *time.Time
	var pApproved *time.Time
	var pApprovedBy *uuid.UUID
	var pVisibility string
	var jNodesRaw []byte
	err = tx.QueryRow(ctx, `SELECT j.action,j.digest,j.lease_owner,j.status,j.lease_until,j.lease_id,j.nodes,j.pool,p.status,p.approved_at,p.approved_by,p.visibility,p.digest,p.pool
		FROM personal_image_jobs j JOIN personal_images p ON p.id=j.image_id
		WHERE j.image_id=$1 FOR UPDATE OF j, p`, imageID).
		Scan(&jAction, &jDigest, &jOwner, &jStatus, &jUntil, &jLease, &jNodesRaw, &jPool, &pStatus, &pApproved, &pApprovedBy, &pVisibility, &pDigest, &pPool)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if jStatus != "leased" || jAction != action || jDigest != digest || jOwner != owner || jLease != leaseID || jUntil == nil || !jUntil.After(now) ||
		jDigest != pDigest || jPool != pPool {
		return false, nil
	}
	var target []string
	_ = json.Unmarshal(jNodesRaw, &target)
	if !validNodeSet(target) || !validNodeSet(targetNodes) || !sameNodeSet(target, targetNodes) {
		return false, nil
	}
	if action == "prepare" {
		if pStatus != "pending" && pStatus != "preparing" {
			return false, nil
		}
		if pApproved == nil || pApprovedBy == nil || pVisibility != "private" {
			return false, nil
		}
	}
	if action == "probe" && pStatus != "checking" {
		return false, nil
	}
	status := "failed"
	if ok {
		if action == "probe" {
			status = "pending"
		} else {
			status = "ready"
		}
	} else if action == "probe" {
		status = "failed"
	} else {
		status = "failed"
	}
	// Prepare result must prove every configured target node and the exact
	// digest-bound image reference. Probe uses the original target nodes.
	if action == "prepare" && ok {
		if !validNodeSet(nodes) || !sameNodeSet(target, nodes) || !sameNodeSet(targetNodes, nodes) {
			return false, nil
		}
		if imageRef != "lab.local/personal@"+digest {
			return false, nil
		}
	}
	// On prepare success preserve probe jupyter/checks; on probe success store
	// the probe's reviewed values. Static W3 data is never written here.
	fields := map[string]any{"status": status, "reason": reason, "updated_at": now}
	if action == "probe" {
		fields["checks"] = mustJSON(checks)
		fields["jupyter"] = resultJupyter
	}
	if action == "prepare" && ok {
		fields["image_ref"] = imageRef
		fields["environment"] = "pi-" + strings.ReplaceAll(imageID.String(), "-", "")
	}
	if action == "prepare" && !ok {
		fields["image_ref"] = ""
		fields["environment"] = ""
	}
	sets := []string{"status=$2", "reason=$3", "updated_at=$4"}
	vals := []any{imageID, status, reason, now}
	i := 5
	for k, v := range fields {
		if k == "status" || k == "reason" || k == "updated_at" {
			continue
		}
		sets = append(sets, k+"=$"+itoa(i))
		vals = append(vals, v)
		i++
	}
	tag, err := tx.Exec(ctx, `UPDATE personal_images SET `+strings.Join(sets, ",")+` WHERE id=$1 AND status=$`+itoa(i), append(vals, pStatus)...)
	if err != nil {
		return false, err
	}
	if tag.RowsAffected() != 1 {
		return false, nil
	}
	jobStatus := "failed"
	if ok {
		jobStatus = "completed"
	}
	nodesJSON := mustJSON(target)
	if action == "prepare" && ok {
		nodesJSON = mustJSON(nodes)
	} else if action == "prepare" {
		nodesJSON = mustJSON(target)
	}
	tag, err = tx.Exec(ctx, `UPDATE personal_image_jobs SET status=$2,lease_owner='',lease_id=NULL,lease_until=NULL,nodes=$3,updated_at=$4 WHERE image_id=$1 AND lease_id=$5 AND lease_owner=$6`, imageID, jobStatus, nodesJSON, now, leaseID, owner)
	if err != nil {
		return false, err
	}
	if tag.RowsAffected() != 1 {
		return false, nil
	}
	if err := tx.Commit(ctx); err != nil {
		return false, err
	}
	return true, nil
}

func mustJSON(v any) []byte { b, _ := json.Marshal(v); return b }
