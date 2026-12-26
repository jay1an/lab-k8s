package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// CommitReservation converts a reservation into usage. Reserved and used are
// moved in the same statement pair, inside one transaction.
func (s *PG) CommitReservation(ctx context.Context, id uuid.UUID, buildID, workspaceID uuid.UUID, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	if r.WorkspaceID != workspaceID {
		return nil, model.NewError(model.CodeAccessDenied, "reservation does not belong to this workspace")
	}
	switch r.State {
	case model.ReservationCommitted:
		return r, tx.Commit(ctx)
	case model.ReservationReleased, model.ReservationExpired:
		return nil, model.NewError(model.CodeConflict, "reservation is no longer active").
			WithDetail("state", string(r.State))
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return nil, err
	}
	if err := acct.Commit(r.Spec, r.AddsWorkspace); err != nil {
		return nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='COMMITTED', committed_at=$2 WHERE id=$1`, id, now); err != nil {
		return nil, err
	}
	if r.GrantID != nil {
		if _, err := tx.Exec(ctx, `UPDATE grants SET uses_consumed = uses_consumed + 1 WHERE id=$1`, *r.GrantID); err != nil {
			return nil, err
		}
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.commit", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: id.String(), Decision: "allow",
		NewState:    map[string]any{"state": "COMMITTED", "build_id": buildID},
		WorkspaceID: &r.WorkspaceID, GrantID: r.GrantID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetReservation(ctx, id)
}

// ReleaseReservation drops a RESERVED reservation. Committed capacity is
// released by the workload stop path, never here.
func (s *PG) ReleaseReservation(ctx context.Context, id uuid.UUID, reason model.ReleaseReason, now time.Time) (*model.Reservation, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	switch r.State {
	case model.ReservationReleased, model.ReservationExpired:
		return r, tx.Commit(ctx)
	case model.ReservationCommitted:
		return nil, model.NewError(model.CodeConflict, "a committed reservation cannot be released; stop the workspace instead")
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return nil, err
	}
	if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return nil, err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return nil, err
	}
	if err := releaseGPUTypeTx(ctx, tx, r.Spec); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='RELEASED', released_at=$2, release_reason=$3 WHERE id=$1`,
		id, now, reason); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.release", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: id.String(), Decision: "info", Reason: string(reason),
		NewState: map[string]any{"state": "RELEASED"}, WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetReservation(ctx, id)
}

func (s *PG) expireOne(ctx context.Context, id uuid.UUID, now time.Time) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	r, err := getReservationTx(ctx, tx, id)
	if err != nil {
		return err
	}
	if r.State != model.ReservationReserved {
		return model.NewError(model.CodeConflict, "not reserved")
	}
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return err
	}
	if err := acct.Release(r.Spec, r.AddsWorkspace); err != nil {
		return err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return err
	}
	if err := releaseGPUTypeTx(ctx, tx, r.Spec); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='EXPIRED', released_at=$2, release_reason='timed_out' WHERE id=$1`, id, now); err != nil {
		return err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.expire", ActorID: uuid.Nil, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: id.String(), Decision: "info", Reason: "timed_out",
		NewState: map[string]any{"state": "EXPIRED"}, WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// GetReservation loads one reservation.
func (s *PG) GetReservation(ctx context.Context, id uuid.UUID) (*model.Reservation, error) {
	return getReservationTx(ctx, s.pool, id)
}

const reservationCols = `id, subject_id, workspace_id, grant_id, pool_id, cpu_millicores, memory_bytes,
	gpu_standard, gpu_premium, gpu_type_id, scratch_bytes, state, adds_workspace, build_intent_id, created_at, expires_at,
	committed_at, released_at, release_reason, build_id, spec_revision, extra_gpu_cards`

func scanReservation(row pgx.Row) (*model.Reservation, error) {
	var r model.Reservation
	var releaseReason *string
	err := row.Scan(&r.ID, &r.SubjectID, &r.WorkspaceID, &r.GrantID, &r.Pool, &r.Spec.CPUMillicores,
		&r.Spec.MemoryBytes, &r.Spec.GPUStandard, &r.Spec.GPUPremium, &r.Spec.GPUTypeID, &r.Spec.ScratchBytes, &r.State,
		&r.AddsWorkspace, &r.BuildIntentID, &r.CreatedAt, &r.ExpiresAt, &r.CommittedAt, &r.ReleasedAt,
		&releaseReason, &r.BuildID, &r.SpecRevision, &r.ExtraGPUCards)
	if releaseReason != nil {
		r.ReleaseReason = model.ReleaseReason(*releaseReason)
	}
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &r, err
}

func getReservationTx(ctx context.Context, q rowReader, id uuid.UUID) (*model.Reservation, error) {
	return scanReservation(q.QueryRow(ctx, `SELECT `+reservationCols+` FROM reservations WHERE id=$1`, id))
}
