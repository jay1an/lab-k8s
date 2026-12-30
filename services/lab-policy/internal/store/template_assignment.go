package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// Only an explicit opt-in may also change how an existing user can use GPUs.
// The service revision guards simultaneous edits to training-only access,
// which may have the same numerical card limit as a CPU-only account.
type TemplateAssignment struct {
	TemplateRef
	ApplyGPU        bool  `json:"apply_gpu"`
	ServiceRevision int64 `json:"service_revision,omitempty"`
}

func applyTemplateTx(ctx context.Context, tx pgx.Tx, selection TemplateAssignment, actor uuid.UUID,
	subject model.Subject, account *engine.Account, control studentControl) (model.BudgetEdit, *int, error) {
	t, err := loadTemplate(ctx, tx, &selection.TemplateRef, false)
	if err != nil {
		return nil, nil, err
	}
	owner := subject.CoderUserID
	cpu, mem, spaces := int64(t.Cores)*1000, int64(t.MemoryGiB)*engine.GiB, int64(t.Workspaces)
	if cpu < account.Usage.CPUMillicores+account.Reserved.CPUMillicores || mem < account.Usage.MemoryBytes+account.Reserved.MemoryBytes ||
		spaces < account.Usage.Workspaces+account.Reserved.Workspaces {
		return nil, nil, studentConflict("student_busy")
	}
	edit := model.BudgetEdit{"cpu_millicores": &cpu, "memory_bytes": &mem, "max_workspaces": &spaces}
	home, err := readHome(ctx, tx, owner)
	if err != nil {
		return nil, nil, err
	}
	// An unapplied resize and the actual PVC may each be larger than the
	// last displayed budget. Preserve both and don't accidentally retry.
	target := int64(t.HomeGiB) * engine.GiB
	if !home.Configured() {
		return nil, nil, studentConflict("student_needs_disk")
	}
	if greaterThanAll(target, home.HardLimitBytes, home.RequestedBytes, account.Limits.HomeBytes) {
		edit["home_bytes"] = &target
	}
	if selection.ApplyGPU {
		if !control.managed || selection.ServiceRevision <= 0 {
			return nil, nil, studentConflict("student_changed")
		}
		if err = assignStudentGPUTx(ctx, tx, actor, subject, selection.ServiceRevision, account.Limits, t); err != nil {
			return nil, nil, err
		}
		cards := int64(t.GPUs)
		edit["gpu_standard"] = &cards
	} else if selection.ServiceRevision != 0 {
		return nil, nil, model.NewError(model.CodeValidationFailed, "unexpected service revision")
	}
	return edit, &t.MonthlyCredits, nil
}

func greaterThanAll(target int64, limits ...*int64) bool {
	for _, limit := range limits {
		if limit != nil && target <= *limit {
			return false
		}
	}
	return true
}

func assignStudentGPUTx(ctx context.Context, tx pgx.Tx, actor uuid.UUID, subject model.Subject, rev int64, limits model.Budget, t ResourceTemplate) error {
	var id uuid.UUID
	var options StudentOptions
	err := tx.QueryRow(ctx, `SELECT id,settings FROM student_services WHERE owner_id=$1 AND revision=$2 AND retirement='' FOR UPDATE`,
		subject.CoderUserID, rev).Scan(&id, &options)
	if errors.Is(err, pgx.ErrNoRows) {
		return studentConflict("student_changed")
	}
	if err != nil {
		return err
	}
	if limits.GPUStandard == nil || *limits.GPUStandard != options.GPUs || (limits.GPUPremium != nil && *limits.GPUPremium != 0) {
		return studentConflict("student_custom")
	}
	if options.GPUs == t.GPUs && options.Training == t.Training {
		return nil
	}
	options.GPUs, options.Training = t.GPUs, t.Training
	// Same withdrawal, activity, retirement, authority and synchronization
	// checks as an individual edit. Keep folders and advisors unchanged.
	return editServicesTx(ctx, tx, id, actor, rev, subject.Username, "save", &options)
}
