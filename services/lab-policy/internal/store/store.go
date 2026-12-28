// Package store persists the policy state in PostgreSQL. It is the only writer
// of the ledger: every reservation, commit and release happens in a single
// transaction that also updates the counters.
package store

import (
	"context"
	"encoding/base64"
	"errors"
	"fmt"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// ErrNotFound is returned when an object does not exist or is not visible to
// the caller.
var ErrNotFound = errors.New("not found")

// ErrConflict is returned for optimistic state conflicts.
var ErrConflict = errors.New("conflict")

// PG is the PostgreSQL-backed store.
type PG struct {
	pool     *pgxpool.Pool
	locks    *pgxpool.Pool
	activity gpuActivity
}

// A read that can be performed on a pool or inside a transaction.
type rowReader interface {
	QueryRow(context.Context, string, ...any) pgx.Row
}

type rowsReader interface {
	Query(context.Context, string, ...any) (pgx.Rows, error)
}

// Open connects to PostgreSQL and applies migrations.
func Open(ctx context.Context, dsn string) (*PG, error) {
	s, err := OpenExisting(ctx, dsn)
	if err != nil {
		return nil, err
	}
	if err := s.Migrate(ctx); err != nil {
		s.Close()
		return nil, err
	}
	return s, nil
}

// OpenExisting connects to a provisioned database without upgrading its schema.
// Maintenance commands must not migrate the database as a side effect.
func OpenExisting(ctx context.Context, dsn string) (*PG, error) {
	return openPools(ctx, dsn, false)
}

// OpenReadOnly skips migrations and asks PostgreSQL to reject accidental
// writes by default. This does not replace database role restrictions.
func OpenReadOnly(ctx context.Context, dsn string) (*PG, error) {
	return openPools(ctx, dsn, true)
}

func openPools(ctx context.Context, dsn string, readOnly bool) (*PG, error) {
	cfg, err := pgxpool.ParseConfig(dsn)
	if err != nil {
		return nil, fmt.Errorf("parse dsn: %w", err)
	}
	if readOnly {
		cfg.ConnConfig.RuntimeParams["default_transaction_read_only"] = "on"
	}
	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		return nil, fmt.Errorf("connect: %w", err)
	}
	if err := pool.Ping(ctx); err != nil {
		pool.Close()
		return nil, fmt.Errorf("ping: %w", err)
	}
	// Session locks span HTTP calls and writes. A waiter must not take a
	// data connection needed by the handler that already owns the lock.
	lockCfg := cfg.Copy()
	lockCfg.MinConns, lockCfg.MinIdleConns = 0, 0
	lockCfg.MaxConns = min(4, cfg.MaxConns)
	lockCfg.MaxConnIdleTime = time.Minute
	locks, err := pgxpool.NewWithConfig(ctx, lockCfg)
	if err != nil {
		pool.Close()
		return nil, fmt.Errorf("request locks: %w", err)
	}
	return &PG{pool: pool, locks: locks}, nil
}

func (s *PG) Close() {
	s.locks.Close()
	s.pool.Close()
}
func (s *PG) Pool() *pgxpool.Pool { return s.pool }

// ListFilter is shared by list endpoints.
type ListFilter struct {
	Limit  int
	Cursor string
	// Order is created_at or -created_at (default).
	Order string
}

// Page is a keyset cursor of (created_at, id).
func encodeCursor(t time.Time, id uuid.UUID) string {
	return base64.RawURLEncoding.EncodeToString([]byte(t.UTC().Format(time.RFC3339Nano) + "|" + id.String()))
}

func decodeCursor(c string) (time.Time, uuid.UUID, error) {
	raw, err := base64.RawURLEncoding.DecodeString(c)
	if err != nil {
		return time.Time{}, uuid.Nil, fmt.Errorf("bad cursor")
	}
	parts := strings.SplitN(string(raw), "|", 2)
	if len(parts) != 2 {
		return time.Time{}, uuid.Nil, fmt.Errorf("bad cursor")
	}
	t, err := time.Parse(time.RFC3339Nano, parts[0])
	if err != nil {
		return time.Time{}, uuid.Nil, fmt.Errorf("bad cursor")
	}
	id, err := uuid.Parse(parts[1])
	if err != nil {
		return time.Time{}, uuid.Nil, fmt.Errorf("bad cursor")
	}
	return t, id, nil
}

func clampLimit(n int) int {
	if n <= 0 {
		return 50
	}
	if n > 200 {
		return 200
	}
	return n
}

// EnsureSubject creates the subject on first sight with safe defaults: basic
// tier, active, default budget, and a NOT_CONFIGURED home. It never grants
// admin and never grants unlimited quota.
func (s *PG) EnsureSubject(ctx context.Context, id uuid.UUID, username, displayName string) (*model.Subject, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)

	existing, err := readSubject(ctx, tx, id)
	if err == nil {
		// Session checks only carry the login name. A missing display name
		// must not erase a name entered during registration.
		if displayName == "" && existing.Username == username {
			displayName = existing.DisplayName
		}
		if existing.DisplayName != displayName || existing.Username != username {
			if _, err = tx.Exec(ctx, `UPDATE subjects SET username=$2, display_name=$3, updated_at=now() WHERE coder_user_id=$1`,
				id, username, displayName); err != nil {
				return nil, err
			}
			existing.Username, existing.DisplayName = username, displayName
		}
		return existing, tx.Commit(ctx)
	}
	if !errors.Is(err, ErrNotFound) {
		return nil, err
	}

	subject, err := createSubjectTx(ctx, tx, id, username, displayName)
	if err != nil {
		return nil, err
	}
	return subject, tx.Commit(ctx)
}

// createSubjectTx installs the default records together. A competing insert
// or an earlier visit must not rename an existing identity during linkage.
func createSubjectTx(ctx context.Context, tx pgx.Tx, id uuid.UUID, username, displayName string) (*model.Subject, error) {
	b := engine.DefaultBudget(model.TierBasic)
	created, err := tx.Exec(ctx, `
		INSERT INTO subjects (coder_user_id, username, display_name, tier, is_admin, status)
		VALUES ($1,$2,$3,'basic',false,'active') ON CONFLICT (coder_user_id) DO NOTHING`, id, username, displayName)
	if err != nil {
		return nil, fmt.Errorf("insert subject: %w", err)
	}
	if created.RowsAffected() == 0 {
		// A concurrent first request committed the subject and all dependent
		// defaults together. Re-read the committed row with a fresh snapshot.
		return readSubject(ctx, tx, id)
	}
	if _, err := tx.Exec(ctx, `
		INSERT INTO budgets (coder_user_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, max_workspaces, scratch_bytes, home_bytes)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8)`,
		id, b.CPUMillicores, b.MemoryBytes, b.GPUStandard, b.GPUPremium, b.MaxWorkspaces, b.ScratchBytes, b.HomeBytes); err != nil {
		return nil, fmt.Errorf("insert budget: %w", err)
	}
	if _, err := tx.Exec(ctx, `INSERT INTO ledger (coder_user_id) VALUES ($1)`, id); err != nil {
		return nil, fmt.Errorf("insert ledger: %w", err)
	}
	if _, err := tx.Exec(ctx, `INSERT INTO homes (coder_user_id, status) VALUES ($1,'NOT_CONFIGURED')`, id); err != nil {
		return nil, fmt.Errorf("insert home: %w", err)
	}
	return &model.Subject{CoderUserID: id, Username: username, DisplayName: displayName,
		Tier: model.TierBasic, IsAdmin: false, Status: model.AccountActive}, nil
}

func subjectFields(sub *model.Subject) []any {
	return []any{&sub.CoderUserID, &sub.Username, &sub.DisplayName, &sub.Tier, &sub.IsAdmin, &sub.Status}
}

func scanSubject(row pgx.Row) (*model.Subject, error) {
	var sub model.Subject
	if err := row.Scan(subjectFields(&sub)...); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &sub, nil
}

// Every Subject, including a newly linked session, uses the same platform
// administrator membership as IsAdmin. The legacy flag is never authority.
const subjectReadCols = `s.coder_user_id, s.username, s.display_name, s.tier,
	EXISTS(SELECT FROM platform_admins a WHERE a.coder_user_id=s.coder_user_id), s.status`

// lockSubjectTx is the first owner lock for admission, quota and storage
// transactions. Read dependent rows in subsequent statements, after waiting.
func lockSubjectTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.Subject, error) {
	return scanSubject(tx.QueryRow(ctx, `SELECT `+subjectReadCols+` FROM subjects s WHERE s.coder_user_id=$1 FOR UPDATE OF s`, id))
}

func readSubject(ctx context.Context, db rowReader, id uuid.UUID) (*model.Subject, error) {
	return scanSubject(db.QueryRow(ctx, `SELECT `+subjectReadCols+` FROM subjects s WHERE s.coder_user_id=$1`, id))
}

// GetSubject loads one subject.
func (s *PG) GetSubject(ctx context.Context, id uuid.UUID) (*model.Subject, error) {
	return readSubject(ctx, s.pool, id)
}

// PoolForTemplate maps a Coder template to a pool. Unknown templates are not
// mapped, which makes the caller fail closed.
func (s *PG) PoolForTemplate(ctx context.Context, templateID uuid.UUID) (model.PoolID, bool, error) {
	var pool model.PoolID
	err := s.pool.QueryRow(ctx, `SELECT pool_id FROM pool_templates WHERE template_id=$1`, templateID).Scan(&pool)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", false, nil
	}
	if err != nil {
		return "", false, err
	}
	return pool, true, nil
}

// ListPools returns pool capabilities.
func (s *PG) ListPools(ctx context.Context) ([]model.Pool, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT id, display_name, open, closed_reason, gpu_model, gpu_count_total, gpu_count_allocated,
		       max_lease_seconds, requires_approval_for
		FROM resource_pools ORDER BY array_position(ARRAY['cpu','gpu-standard','gpu-premium','system'], id)`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.Pool
	for rows.Next() {
		var p model.Pool
		var approvals []string
		if err := rows.Scan(&p.ID, &p.DisplayName, &p.Open, &p.ClosedReason, &p.GPUModel,
			&p.GPUCountTotal, &p.GPUCountAllocated, &p.MaxLeaseSeconds, &approvals); err != nil {
			return nil, err
		}
		for _, a := range approvals {
			p.RequiresApprovalFor = append(p.RequiresApprovalFor, model.Tier(a))
		}
		out = append(out, p)
	}
	return out, rows.Err()
}

// At most one live training run can hold an approval. Read the actual job
// deadline rather than deriving a running state from the start window.
const grantTraining = ` FROM training_jobs job
    WHERE job.grant_id=grants.id AND job.owner_id=grants.subject_id AND job.phase='train'
      AND job.status IN ('starting','running')`

// Only single-use approvals change lifecycle state to IN_USE. A shared
// grant can still be usable by a workspace while backing an independent job.
const runDeadline = "(SELECT job.deadline" + grantTraining + " AND grants.gpu_scope='training')"
const activeTrainingID = "(SELECT job.id" + grantTraining + ") AS active_training_id"

const grantColumns = `id, subject_id, request_id, pool_id, max_cpu, max_memory, max_gpu_standard,
    max_gpu_premium, gpu_type_id, max_scratch, max_uses, max_concurrent, uses_consumed,
    workspace_id, valid_from, valid_until, revoked_at, revoke_reason, created_by, created_at,
    gpu_scope, run_seconds, dispatched_at, ` + runDeadline + ", " + activeTrainingID

func grantFields(g *model.Grant) []any {
	return []any{&g.ID, &g.SubjectID, &g.RequestID, &g.Pool, &g.MaxSpec.CPUMillicores,
		&g.MaxSpec.MemoryBytes, &g.MaxSpec.GPUStandard, &g.MaxSpec.GPUPremium, &g.MaxSpec.GPUTypeID, &g.MaxSpec.ScratchBytes,
		&g.MaxUses, &g.MaxConcurrent, &g.UsesConsumed, &g.WorkspaceID, &g.ValidFrom, &g.ValidUntil,
		&g.RevokedAt, &g.RevokeReason, &g.CreatedBy, &g.CreatedAt, &g.GPUScope, &g.RunSeconds, &g.DispatchedAt, &g.RunDeadline, &g.ActiveTrainingID}
}

func scanGrant(row pgx.Row) (model.Grant, error) {
	var g model.Grant
	err := row.Scan(grantFields(&g)...)
	g.GPUTier = model.GPUTierForPool(g.Pool)
	return g, err
}

// GrantsForSubject returns every grant for a subject, newest first.
func (s *PG) GrantsForSubject(ctx context.Context, id uuid.UUID) ([]model.Grant, error) {
	return grantsForSubject(ctx, s.pool, id)
}

func grantsForSubject(ctx context.Context, db rowsReader, id uuid.UUID) ([]model.Grant, error) {
	rows, err := db.Query(ctx, `
		SELECT `+grantColumns+` FROM grants WHERE subject_id=$1 ORDER BY created_at DESC`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	return scanGrants(rows)
}

func scanGrants(rows pgx.Rows) ([]model.Grant, error) {
	var out []model.Grant
	for rows.Next() {
		g, err := scanGrant(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, g)
	}
	return out, rows.Err()
}
