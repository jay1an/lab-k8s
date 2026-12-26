package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// RegisterBindingRevision supports explicit registration from a verified Coder
// build. The normal admit path already holds this same subject lock.
func (s *PG) RegisterBindingRevision(ctx context.Context, b model.WorkspaceBinding) (*model.WorkspaceBinding, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	r, err := lockedReservationTx(ctx, tx, b.ReservationID)
	if errors.Is(err, ErrNotFound) {
		return nil, model.NewError(model.CodeValidationFailed, "the reservation does not exist")
	}
	if err != nil {
		return nil, err
	}
	saved, err := bindWorkspaceTx(ctx, tx, r, b)
	if err != nil {
		return nil, err
	}
	return saved, tx.Commit(ctx)
}

func validateBinding(b model.WorkspaceBinding, r *model.Reservation) error {
	want := model.NamespaceFor(b.CoderUserID)
	if b.Namespace != want {
		return model.NewError(model.CodeAccessDenied,
			"the namespace does not match the server derivation").
			WithDetail("reason", "namespace_mismatch").WithDetail("expected", want)
	}
	if b.OwnerLabel != "" && b.OwnerLabel != model.OwnerLabel(b.CoderUserID) {
		return model.NewError(model.CodeAccessDenied, "the owner label does not match the subject").
			WithDetail("reason", "owner_label_mismatch")
	}
	if b.HomeClaim != "" && b.HomeClaim != model.HomeClaim(b.CoderUserID) {
		return model.NewError(model.CodeAccessDenied, "the home claim does not match the subject").
			WithDetail("reason", "home_claim_mismatch")
	}

	if r.ID != b.ReservationID || r.WorkspaceID != b.WorkspaceID || r.SubjectID != b.CoderUserID ||
		r.BuildID == nil || b.BuildID == nil || *r.BuildID != *b.BuildID {
		return model.NewError(model.CodeAccessDenied, "the reservation does not belong to this workspace and build").
			WithDetail("reason", "reservation_mismatch")
	}
	if r.State != model.ReservationReserved && r.State != model.ReservationCommitted {
		return model.NewError(model.CodeConflict, "the reservation is no longer active")
	}
	if b.SpecRevision != 0 && b.SpecRevision != r.SpecRevision || b.Pool != "" && b.Pool != r.Pool || b.Spec != r.Spec {
		return model.NewError(model.CodeValidationFailed, "the binding spec does not match the reservation").
			WithDetail("reason", "spec_mismatch")
	}
	return nil
}

// The caller holds the subject lock, acquired before reading the reservation.
// A retry must return the complete frozen row, even if the catalog has changed.
func bindWorkspaceTx(ctx context.Context, tx pgx.Tx, r *model.Reservation, b model.WorkspaceBinding) (*model.WorkspaceBinding, error) {
	if err := validateBinding(b, r); err != nil {
		return nil, err
	}
	b.Pool, b.SpecRevision = r.Pool, r.SpecRevision
	var previous model.WorkspaceBinding
	err := tx.QueryRow(ctx, `SELECT `+bindingColumns+` FROM workspace_bindings b WHERE b.workspace_id=$1 AND b.build_id=$2`, b.WorkspaceID, *b.BuildID).Scan(bindingFields(&previous)...)
	if err == nil {
		if previous.ReservationID != r.ID || previous.CoderUserID != r.SubjectID || previous.Spec != r.Spec ||
			previous.SpecRevision != r.SpecRevision || previous.Pool != r.Pool || previous.Namespace != b.Namespace ||
			previous.TemplateID != b.TemplateID || previous.TemplateVersionID != b.TemplateVersionID {
			return nil, model.NewError(model.CodeConflict, "this build already has a different binding").
				WithDetail("reason", "binding_replay_conflict")
		}
		return &previous, nil
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return nil, err
	}

	// The selector and memory are determined by the approved catalog. Neither
	// a caller-provided hardware description nor a CPU build can override it.
	selector := map[string]string{}
	b.GPUVisibleMemoryBytes, b.GPUNominalMemoryBytes = 0, 0
	b.GPUWholeCard, b.GPUMixedCardNode = false, false
	if b.Spec.GPUTypeID != "" {
		gpu, err := getGPUType(ctx, tx, b.Spec.GPUTypeID)
		if err != nil && !errors.Is(err, ErrNotFound) {
			return nil, err
		}
		if gpu == nil || !gpu.WholeCard || gpu.MixedCardNode || !gpu.NodeSelectorsVerified || len(gpu.NodeSelector) == 0 {
			return nil, model.NewError(model.CodeConflict, "the GPU type has no trusted selector")
		}
		selector = gpu.NodeSelector
		b.GPUVisibleMemoryBytes, b.GPUNominalMemoryBytes = gpu.VisibleMemoryBytes, gpu.NominalMemoryBytes
		b.GPUWholeCard, b.GPUMixedCardNode = gpu.WholeCard, gpu.MixedCardNode
	}
	row := tx.QueryRow(ctx, `INSERT INTO workspace_bindings AS b (workspace_id, workspace_name,
		coder_user_id, template_id, template_version_id, namespace, pool_id, cpu_millicores,
		memory_bytes, gpu_standard, gpu_premium, gpu_type_id, scratch_bytes, reservation_id, build_id,
		registered_at, spec_revision, owner_label, home_claim, gpu_node_selector, gpu_visible_memory_bytes, gpu_nominal_memory_bytes, gpu_whole_card, gpu_mixed_card_node)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,$22,$23,$24) RETURNING `+bindingColumns,
		b.WorkspaceID, b.WorkspaceName, b.CoderUserID, b.TemplateID, b.TemplateVersionID,
		b.Namespace, b.Pool, b.Spec.CPUMillicores, b.Spec.MemoryBytes, b.Spec.GPUStandard,
		b.Spec.GPUPremium, b.Spec.GPUTypeID, b.Spec.ScratchBytes, b.ReservationID, b.BuildID, b.RegisteredAt,
		b.SpecRevision, model.OwnerLabel(b.CoderUserID), model.HomeClaim(b.CoderUserID), selector, b.GPUVisibleMemoryBytes, b.GPUNominalMemoryBytes, b.GPUWholeCard, b.GPUMixedCardNode)
	var saved model.WorkspaceBinding
	if err := row.Scan(bindingFields(&saved)...); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "binding.register", ActorID: uuid.Nil, SubjectID: &b.CoderUserID,
		ResourceType: "workspace_binding", ResourceID: b.WorkspaceID.String(), Decision: "info",
		NewState:    map[string]any{"namespace": b.Namespace, "spec": b.Spec, "spec_revision": b.SpecRevision},
		WorkspaceID: &b.WorkspaceID, OccurredAt: b.RegisteredAt,
	}); err != nil {
		return nil, err
	}

	return &saved, nil
}
