package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// Revision is present only for installed accounts outside student services.
// A registration awaiting its worker receipt must never become editable here.
type TrainingAccess struct {
	Enabled  bool   `json:"enabled"`
	Mode     string `json:"mode,omitempty"`
	Revision int64  `json:"revision,omitempty"`
}

type TrainingEdit struct {
	Mode     string `json:"mode"`
	Revision int64  `json:"revision"`
}

// The account lock serializes edits with submission and dispatch. A stale
// volume or a removed administrator requires a fresh installation receipt.
func editTrainingTx(ctx context.Context, tx pgx.Tx, owner, actor uuid.UUID, edit TrainingEdit) (string, error) {
	switch edit.Mode {
	case "shared", "approval", "single", "disabled":
	default:
		return "", model.NewError(model.CodeValidationFailed, "invalid training mode")
	}
	var previous string
	var busy bool
	err := tx.QueryRow(ctx, `SELECT b.mode, EXISTS(SELECT FROM training_jobs WHERE owner_id=b.owner_id AND finished_at IS NULL)
        FROM training_bindings b JOIN homes h ON h.coder_user_id=b.owner_id AND h.volume_name=b.volume_name
        WHERE b.owner_id=$1 AND b.revision=$2
        AND (b.origin='administrator')=EXISTS(SELECT FROM platform_admins WHERE coder_user_id=b.owner_id)
        AND NOT EXISTS(SELECT FROM student_services WHERE owner_id=b.owner_id)
        FOR UPDATE OF b`, owner, edit.Revision).Scan(&previous, &busy)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", studentConflict("settings_changed")
	}
	if err != nil {
		return "", err
	}
	if busy {
		return "", studentConflict("student_busy")
	}
	if edit.Mode == "disabled" {
		if err = withdrawTrainingApprovals(ctx, tx, owner, actor); err != nil {
			return "", err
		}
	}
	_, err = tx.Exec(ctx, `UPDATE training_bindings SET mode=$2,revision=revision+1 WHERE owner_id=$1`, owner, edit.Mode)
	return previous, err
}
