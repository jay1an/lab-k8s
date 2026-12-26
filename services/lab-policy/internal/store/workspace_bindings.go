package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

type WorkspaceExtraLease struct {
	ReservationID uuid.UUID
	GrantID       *uuid.UUID
	BaseCards     int
	Cards         int
	ValidUntil    *time.Time
	State         string
}

// Keep one scan shape for latest-version reads. The oldest data predates
// spec revisions and still permits NULL GPU limits.
const bindingColumns = `b.workspace_id,b.workspace_name,b.coder_user_id,b.template_id,
    b.template_version_id,b.namespace,b.pool_id,b.cpu_millicores,b.memory_bytes,
    b.gpu_standard,b.gpu_premium,b.gpu_type_id,b.scratch_bytes,b.reservation_id,
    b.build_id,b.registered_at,b.spec_revision,COALESCE(b.gpu_node_selector,'{}'::jsonb),
    COALESCE(b.gpu_visible_memory_bytes,0),COALESCE(b.gpu_nominal_memory_bytes,0),
    b.gpu_whole_card,b.gpu_mixed_card_node`

func bindingFields(b *model.WorkspaceBinding) []any {
	return []any{&b.WorkspaceID, &b.WorkspaceName, &b.CoderUserID, &b.TemplateID, &b.TemplateVersionID,
		&b.Namespace, &b.Pool, &b.Spec.CPUMillicores, &b.Spec.MemoryBytes, &b.Spec.GPUStandard,
		&b.Spec.GPUPremium, &b.Spec.GPUTypeID, &b.Spec.ScratchBytes, &b.ReservationID, &b.BuildID, &b.RegisteredAt,
		&b.SpecRevision, &b.GPUNodeSelector, &b.GPUVisibleMemoryBytes, &b.GPUNominalMemoryBytes, &b.GPUWholeCard, &b.GPUMixedCardNode}
}

// LatestBinding returns the newest spec revision for a workspace.
func (s *PG) LatestBinding(ctx context.Context, ws uuid.UUID) (*model.WorkspaceBinding, error) {
	var b model.WorkspaceBinding
	err := s.pool.QueryRow(ctx, `SELECT `+bindingColumns+` FROM workspace_bindings b
        WHERE b.workspace_id=$1 ORDER BY b.spec_revision DESC LIMIT 1`, ws).Scan(bindingFields(&b)...)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return &b, nil
}

// GetBinding keeps the not-found semantics used by direct callers.
func (s *PG) GetBinding(ctx context.Context, ws uuid.UUID) (*model.WorkspaceBinding, error) {
	b, err := s.LatestBinding(ctx, ws)
	if err == nil && b == nil {
		return nil, ErrNotFound
	}
	return b, err
}

const leaseColumns = `r.id,g.id,COALESCE(r.gpu_standard+r.gpu_premium,0),
    COALESCE(r.extra_gpu_cards,0),COALESCE(r.state,''),g.valid_until`
const extraGrantJoin = ` LEFT JOIN grants g ON g.id=r.grant_id AND g.subject_id=r.subject_id AND g.gpu_scope='tier_extra' `

type workspaceLeaseRow struct {
	id, grant    *uuid.UUID
	total, extra int
	state        string
	until        *time.Time
}

func (r *workspaceLeaseRow) fields() []any {
	return []any{&r.id, &r.grant, &r.total, &r.extra, &r.state, &r.until}
}

func (r workspaceLeaseRow) lease(now time.Time) *WorkspaceExtraLease {
	if r.id == nil {
		return nil
	}
	result := &WorkspaceExtraLease{ReservationID: *r.id, GrantID: r.grant, BaseCards: r.total - r.extra, Cards: r.extra, ValidUntil: r.until}
	if r.extra > 0 {
		switch {
		case r.state == "RELEASED" || r.state == "EXPIRED":
			result.State = "released"
		case r.until != nil && now.Before(*r.until):
			result.State = "active"
		default:
			result.State = "expired"
		}
	}
	return result
}

// WorkspaceExtraLease reads one build, including older released revisions.
func (s *PG) WorkspaceExtraLease(ctx context.Context, workspace, owner, buildID uuid.UUID, now time.Time) (*WorkspaceExtraLease, error) {
	var row workspaceLeaseRow
	err := s.pool.QueryRow(ctx, `SELECT `+leaseColumns+` FROM reservations r`+extraGrantJoin+`
        WHERE r.workspace_id=$1 AND r.subject_id=$2 AND r.build_id=$3
        ORDER BY r.created_at DESC LIMIT 1`, workspace, owner, buildID).Scan(row.fields()...)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return row.lease(now), nil
}

type WorkspacePageRecord struct {
	Binding model.WorkspaceBinding
	Lease   *WorkspaceExtraLease
}

// WorkspacePage reads a single Postgres snapshot. Choose the latest binding
// before filtering by owner so an older owner's revision cannot resurface.
// Only the reservation for this exact revision can supply a lease.
func (s *PG) WorkspacePage(ctx context.Context, owner uuid.UUID, ids []uuid.UUID, now time.Time) (map[uuid.UUID]WorkspacePageRecord, error) {
	if owner == uuid.Nil || len(ids) > 100 {
		return nil, errors.New("invalid workspace page scope")
	}
	records := make(map[uuid.UUID]WorkspacePageRecord, len(ids))
	if len(ids) == 0 {
		return records, nil
	}
	rows, err := s.pool.Query(ctx, `
        WITH latest AS (
            SELECT DISTINCT ON (workspace_id) * FROM workspace_bindings
            WHERE workspace_id=ANY($1::uuid[])
            ORDER BY workspace_id,spec_revision DESC
        )
        SELECT `+bindingColumns+`, `+leaseColumns+`
        FROM latest b
        LEFT JOIN reservations r ON r.id=b.reservation_id AND r.subject_id=b.coder_user_id
            AND r.workspace_id=b.workspace_id AND r.build_id=b.build_id AND r.spec_revision=b.spec_revision
        `+extraGrantJoin+`
        WHERE b.coder_user_id=$2`, ids, owner)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	for rows.Next() {
		var b model.WorkspaceBinding
		var r workspaceLeaseRow
		if err := rows.Scan(append(bindingFields(&b), r.fields()...)...); err != nil {
			return nil, err
		}
		records[b.WorkspaceID] = WorkspacePageRecord{Binding: b, Lease: r.lease(now)}
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return records, nil
}
