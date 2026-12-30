package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// AdmitInput is one build intent presented by the policy bridge.
type AdmitInput struct {
	SubjectID         uuid.UUID
	WorkspaceID       uuid.UUID
	WorkspaceName     string
	TemplateID        uuid.UUID
	TemplateVersionID uuid.UUID
	BuildID           uuid.UUID
	Transition        string
	Spec              model.Spec
	BuildIntentID     uuid.UUID
	SourceIP          string
	Now               time.Time
}

// reserveTx serializes the entire build on its owner. The caller commits
// only after the binding and image have also passed validation.
func reserveTx(ctx context.Context, tx pgx.Tx, in AdmitInput) (*model.Reservation, engine.Decision, error) {
	if in.BuildIntentID == uuid.Nil || in.BuildID == uuid.Nil {
		return nil, engine.Decision{}, model.NewError(model.CodeValidationFailed, "build_id and build_intent_id are required")
	}
	subject, err := lockSubjectTx(ctx, tx, in.SubjectID)
	if errors.Is(err, ErrNotFound) {
		return nil, engine.Decision{}, model.NewError(model.CodeAccessDenied, "unknown subject").
			WithDetail("reason", "subject_not_registered")
	}
	if err != nil {
		return nil, engine.Decision{}, err
	}

	closing, err := studentClosing(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	if closing {
		return nil, engine.Decision{Err: studentConflict("student_changed")}, nil
	}
	acct, err := loadAccountTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	home, err := readHome(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	var migrating bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT 1 FROM home_migrations WHERE owner_id=$1 AND state='COPYING')`, in.SubjectID).Scan(&migrating); err != nil {
		return nil, engine.Decision{}, err
	}
	if migrating {
		return nil, engine.Decision{Allow: false, Err: model.NewError(model.CodeHomeNotReady, "the personal home is being migrated")}, nil
	}

	// The subject row remains locked through registration and commit. Replays
	// never reserve a second card or depend on today's catalog or live usage.
	existing, err := scanReservation(tx.QueryRow(ctx, `SELECT `+reservationCols+` FROM reservations
        WHERE build_intent_id=$1`, in.BuildIntentID))
	if err == nil {
		if existing.SubjectID != in.SubjectID || existing.WorkspaceID != in.WorkspaceID ||
			existing.BuildID == nil || *existing.BuildID != in.BuildID || existing.Spec != in.Spec {
			return nil, engine.Decision{}, model.NewError(model.CodeConflict, "build intent does not match its reservation")
		}
		if existing.State != model.ReservationReserved && existing.State != model.ReservationCommitted {
			return nil, engine.Decision{}, model.NewError(model.CodeConflict, "this build no longer has an active reservation")
		}
		if blocked := engine.WorkspaceReadiness(*subject, *home); blocked != nil {
			return nil, engine.Decision{Err: blocked}, nil
		}
		return existing, engine.Decision{Allow: true, GrantID: existing.GrantID, Effective: acct}, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return nil, engine.Decision{}, err
	}

	grants, err := loadGrantsTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	live, err := loadGrantLiveTx(ctx, tx, in.SubjectID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	poolID, ok, err := poolForTemplateTx(ctx, tx, in.TemplateID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	pools, err := loadPoolsTx(ctx, tx)
	if err != nil {
		return nil, engine.Decision{}, err
	}

	// A new build starts only after the previous instance is confirmed stopped.
	// Moving counters before that confirmation would refund live resources.
	liveRes, err := latestLiveTx(ctx, tx, in.WorkspaceID)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	request := engine.AdmissionInput{
		Subject: *subject, Home: *home, Account: acct, Grants: grants, Pools: pools,
		TemplatePool: poolID, TemplateOK: ok, Spec: in.Spec, WorkspaceID: in.WorkspaceID,
		AddsWorkspace: true, GrantLive: live, Now: in.Now,
	}
	decision := engine.Evaluate(request)
	if liveRes != nil {
		decision = engine.Decision{Err: model.NewError(model.CodeConflict,
			"stop the workspace and wait for confirmed release before starting a different build").
			WithDetail("reason", "previous_instance_still_live")}
	}
	if !decision.Allow {
		err := appendAuditTx(ctx, tx, model.AuditEvent{
			Action: "admission.deny", ActorID: in.SubjectID, SubjectID: &in.SubjectID,
			ResourceType: "workspace", ResourceID: in.WorkspaceID.String(), Decision: "deny",
			Reason: string(decision.Err.Code), SourceIP: in.SourceIP, WorkspaceID: &in.WorkspaceID,
			NewState: map[string]any{"spec": in.Spec, "transition": in.Transition,
				"details": decision.Err.Details, "message": decision.Err.Message},
			OccurredAt: in.Now,
		})
		return nil, decision, err
	}

	effective := acct
	if decision.Effective != nil {
		effective = decision.Effective
	}
	if err := effective.Reserve(in.Spec, request.AddsWorkspace); err != nil {
		return nil, engine.Decision{}, err
	}
	var nextRevision int64
	if err := tx.QueryRow(ctx, `SELECT COALESCE(MAX(spec_revision),0)+1 FROM workspace_bindings
		WHERE workspace_id=$1`, in.WorkspaceID).Scan(&nextRevision); err != nil {
		return nil, engine.Decision{}, err
	}
	if err := takeGPUTypeTx(ctx, tx, in.Spec, poolID, in.Now); err != nil {
		if e, ok := err.(*model.Error); ok {
			return nil, engine.Decision{Err: e}, nil
		}
		return nil, engine.Decision{}, err
	}
	extraCards := 0
	if decision.GrantID != nil {
		var scope string
		if err := tx.QueryRow(ctx, `SELECT gpu_scope FROM grants WHERE id=$1`, *decision.GrantID).Scan(&scope); err != nil {
			return nil, engine.Decision{}, err
		}
		if scope == "tier_extra" {
			var err error
			extraCards, err = extraCardsTx(ctx, tx, acct, in.SubjectID, poolID, in.Spec)
			if err != nil {
				return nil, engine.Decision{}, err
			}
		}
	}
	r := &model.Reservation{
		ID: uuid.New(), SubjectID: in.SubjectID, WorkspaceID: in.WorkspaceID, GrantID: decision.GrantID,
		Pool: poolID, Spec: in.Spec, State: model.ReservationReserved, AddsWorkspace: request.AddsWorkspace,
		BuildIntentID: in.BuildIntentID, BuildID: &in.BuildID, SpecRevision: nextRevision,
		ExtraGPUCards: extraCards, CreatedAt: in.Now, ExpiresAt: in.Now.Add(10 * time.Minute),
	}
	row := tx.QueryRow(ctx, `
		INSERT INTO reservations (id, subject_id, workspace_id, grant_id, pool_id, cpu_millicores, memory_bytes,
			gpu_standard, gpu_premium, gpu_type_id, scratch_bytes, state, adds_workspace, build_intent_id, created_at, expires_at,
			build_id, spec_revision, extra_gpu_cards)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19) RETURNING `+reservationCols,
		r.ID, r.SubjectID, r.WorkspaceID, r.GrantID, r.Pool, r.Spec.CPUMillicores, r.Spec.MemoryBytes,
		r.Spec.GPUStandard, r.Spec.GPUPremium, r.Spec.GPUTypeID, r.Spec.ScratchBytes, string(model.ReservationReserved), r.AddsWorkspace, r.BuildIntentID,
		r.CreatedAt, r.ExpiresAt, r.BuildID, r.SpecRevision, r.ExtraGPUCards)
	r, err = scanReservation(row)
	if err != nil {
		if isUniqueViolation(err) {
			// A conflicting row from another identity is not a replay. A
			// failed statement aborts this transaction, so never query here.
			return nil, engine.Decision{}, model.NewError(model.CodeConflict, "conflicting build reservation")
		}
		return nil, engine.Decision{}, err
	}
	if err := writeAccountTx(ctx, tx, in.SubjectID, effective); err != nil {
		return nil, engine.Decision{}, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "reservation.create", ActorID: in.SubjectID, SubjectID: &in.SubjectID,
		ResourceType: "reservation", ResourceID: r.ID.String(), Decision: "allow",
		WorkspaceID: &in.WorkspaceID, GrantID: decision.GrantID,
		NewState: map[string]any{"spec": in.Spec, "pool": poolID, "transition": in.Transition},
		SourceIP: in.SourceIP, OccurredAt: in.Now,
	}); err != nil {
		return nil, engine.Decision{}, err
	}
	openCreditRun(ctx, tx, r.SubjectID, credits.Run{Source: "workspace", ID: r.ID, GPUType: r.Spec.GPUTypeID,
		Cards: r.Spec.GPUStandard + r.Spec.GPUPremium, Opened: r.CreatedAt}, &r.WorkspaceID, r.BuildID)
	return r, decision, nil
}
