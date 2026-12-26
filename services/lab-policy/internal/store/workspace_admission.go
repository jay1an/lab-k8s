package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// WorkspaceImage selects an optional personal image. InScope is a pure
// rollout check. Ownership and readiness are checked against the locked row.
type WorkspaceImage struct {
	ID      uuid.UUID
	InScope func(*model.PersonalImage) bool
}

type WorkspaceAdmission struct {
	Reservation *model.Reservation
	Binding     *model.WorkspaceBinding
	Image       *model.PersonalImage
}

// AdmitWorkspace commits account usage, card allocation, binding and audit
// together. Never release by ID after a failed retry: another call may have
// already returned this build to the provisioner.
func (s *PG) AdmitWorkspace(ctx context.Context, in AdmitInput, image *WorkspaceImage) (*WorkspaceAdmission, engine.Decision, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	defer tx.Rollback(ctx)

	r, decision, err := reserveTx(ctx, tx, in)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	if !decision.Allow {
		// Keep the rejection event even though no capacity was allocated.
		return nil, decision, tx.Commit(ctx)
	}
	personal, err := workspaceImageTx(ctx, tx, image, r)
	if err != nil {
		return nil, engine.Decision{}, err
	}
	binding, err := bindWorkspaceTx(ctx, tx, r, model.WorkspaceBinding{
		WorkspaceID: in.WorkspaceID, WorkspaceName: in.WorkspaceName, CoderUserID: in.SubjectID,
		TemplateID: in.TemplateID, TemplateVersionID: in.TemplateVersionID,
		Namespace: model.NamespaceFor(in.SubjectID), Pool: r.Pool, Spec: r.Spec,
		ReservationID: r.ID, BuildID: &in.BuildID, SpecRevision: r.SpecRevision, RegisteredAt: in.Now,
	})
	if err != nil {
		return nil, engine.Decision{}, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, engine.Decision{}, err
	}
	return &WorkspaceAdmission{Reservation: r, Binding: binding, Image: personal}, decision, nil
}

func workspaceImageTx(ctx context.Context, tx pgx.Tx, image *WorkspaceImage, r *model.Reservation) (*model.PersonalImage, error) {
	if image == nil {
		return nil, nil
	}
	deny := func(msg string) error {
		return model.NewError(model.CodeAccessDenied, "%s", msg).WithDetail("reason", "personal_image_invalid")
	}
	p, err := scanPersonalImage(tx.QueryRow(ctx, `SELECT `+personalImageCols+` FROM personal_images WHERE id=$1 FOR SHARE`, image.ID))
	if err != nil {
		return nil, err
	}
	if p == nil || !p.WorkspaceReady() {
		return nil, deny("personal image is not ready")
	}
	if image.InScope == nil || !image.InScope(p) || (p.OwnerID != r.SubjectID && p.Visibility != "public") {
		return nil, deny("personal image is not visible to this owner")
	}
	if p.Pool != r.Pool {
		return nil, deny("personal image does not match the workspace template/pool")
	}
	cards := r.Spec.GPUStandard + r.Spec.GPUPremium
	if p.Pool == model.PoolCPU && cards != 0 {
		return nil, deny("CPU personal image cannot request GPU")
	}
	if p.Pool == model.PoolGPUStandard {
		if cards < 1 || r.Spec.GPUTypeID == "" {
			return nil, deny("GPU personal image requires a GPU type and card count")
		}
		gpu, err := getGPUType(ctx, tx, r.Spec.GPUTypeID)
		if err != nil && !errors.Is(err, ErrNotFound) {
			return nil, err
		}
		if gpu == nil || gpu.Tier != "standard" {
			return nil, deny("GPU personal image type does not match its pool")
		}
	}
	return p, nil
}
