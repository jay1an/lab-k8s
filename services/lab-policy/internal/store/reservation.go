package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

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

// Serialize lifecycle changes with admission using the same subject-first
// lock order, then re-read the reservation. Duplicate observations must never
// move another workspace's reserved capacity into usage.
func lockedReservationTx(ctx context.Context, tx pgx.Tx, id uuid.UUID) (*model.Reservation, error) {
	var owner uuid.UUID
	if err := tx.QueryRow(ctx, `SELECT subject_id FROM reservations WHERE id=$1`, id).Scan(&owner); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	if err := tx.QueryRow(ctx, `SELECT coder_user_id FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, owner).Scan(&owner); err != nil {
		return nil, err
	}
	return scanReservation(tx.QueryRow(ctx, `SELECT `+reservationCols+` FROM reservations WHERE id=$1 FOR UPDATE`, id))
}

func commitReservationTx(ctx context.Context, tx pgx.Tx, r *model.Reservation, now time.Time) error {
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return err
	}
	if err := acct.Commit(r.Spec, r.AddsWorkspace); err != nil {
		return err
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, `UPDATE reservations SET state='COMMITTED', committed_at=$2 WHERE id=$1`, r.ID, now); err != nil {
		return err
	}
	if r.GrantID != nil {
		if _, err := tx.Exec(ctx, `UPDATE grants SET uses_consumed = uses_consumed + 1 WHERE id=$1`, *r.GrantID); err != nil {
			return err
		}
	}
	return appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.commit", ActorID: r.SubjectID, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: r.ID.String(), Decision: "allow",
		NewState:    map[string]any{"state": "COMMITTED", "build_id": *r.BuildID},
		WorkspaceID: &r.WorkspaceID, GrantID: r.GrantID, OccurredAt: now,
	})
}

// releaseEvidence is supplied only after the relevant path verifies its
// proof under lockedReservationTx. The caller owns the transaction.
type releaseEvidence struct {
	reason model.ReleaseReason
	uid    string
	scan   uuid.UUID
}

func releaseReservationTx(ctx context.Context, tx pgx.Tx, r *model.Reservation, now time.Time, proof releaseEvidence) (*model.Reservation, error) {
	acct, err := loadAccountTx(ctx, tx, r.SubjectID)
	if err != nil {
		return nil, err
	}
	var ledgerErr *model.Error
	switch r.State {
	case model.ReservationCommitted:
		ledgerErr = acct.ReleaseUsage(r.Spec, r.AddsWorkspace)
	case model.ReservationReserved:
		ledgerErr = acct.Release(r.Spec, r.AddsWorkspace)
	default:
		return nil, model.NewError(model.CodeConflict, "reservation is not live")
	}
	if ledgerErr != nil {
		return nil, ledgerErr
	}
	if err := writeAccountTx(ctx, tx, r.SubjectID, acct); err != nil {
		return nil, err
	}
	if err := releaseGPUTypeTx(ctx, tx, r.Spec); err != nil {
		return nil, err
	}
	result, err := scanReservation(tx.QueryRow(ctx, `UPDATE reservations
		SET state='RELEASED', released_at=$2, release_reason=$3 WHERE id=$1
		RETURNING `+reservationCols, r.ID, now, proof.reason))
	if err != nil {
		return nil, err
	}
	closeWorkspace(ctx, tx, r, now, proof.reason)
	action := "reservation.release"
	fields := map[string]any{"state": "RELEASED", "build_id": r.BuildID}
	if proof.reason == model.ReleaseNeverCreated {
		action = "reservation.release.never_created"
	}
	if proof.uid != "" {
		fields["object_uid"] = proof.uid
	}
	if proof.scan != uuid.Nil {
		fields["scan_id"] = proof.scan
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: action, ActorID: uuid.Nil, SubjectID: &r.SubjectID,
		ResourceType: "reservation", ResourceID: r.ID.String(), Decision: "info",
		Reason: string(proof.reason), NewState: fields, WorkspaceID: &r.WorkspaceID, OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	return result, nil
}
