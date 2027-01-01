package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// Keep the ledger and its grants at the same point in time. A series of
// read-committed queries can report a budget before a change and a grant
// after it. Only database reads belong here, never a Coder or disk probe.
func (s *PG) readSnapshot(ctx context.Context, read func(pgx.Tx) error) error {
	options := pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly}
	err := pgx.BeginTxFunc(ctx, s.pool, options, read)
	if errors.Is(err, pgx.ErrNoRows) {
		return ErrNotFound
	}
	return err
}

// AccountDetails supplies both the signed-in member and the administrator's
// detail page. ManagedGPU is a preview. Mutations check the owner under lock.
type AccountDetails struct {
	SubjectRow
	ManagedGPU        bool
	MonthlyCredits    int
	ServiceRevision   int64
	TrainingAllowance *model.TrainingAllowance
	TrainingAccess    TrainingAccess
	Grants            []model.Grant
}

func (s *PG) AccountDetails(ctx context.Context, owner uuid.UUID) (AccountDetails, error) {
	var out AccountDetails
	err := s.readSnapshot(ctx, func(tx pgx.Tx) error {
		var mode string
		fields := append(out.destinations(), &out.ManagedGPU, &out.MonthlyCredits, &out.ServiceRevision, &mode,
			&out.TrainingAccess.Enabled, &out.TrainingAccess.Mode, &out.TrainingAccess.Revision)
		err := tx.QueryRow(ctx, `SELECT `+subjectViewCols+`,
            EXISTS(SELECT FROM student_services WHERE owner_id=s.coder_user_id), b.gpu_monthly_credits,
            COALESCE((SELECT revision FROM student_services WHERE owner_id=s.coder_user_id),0),
            COALESCE(tr.mode,''),tr.owner_id IS NOT NULL,
            CASE WHEN p.owner_id IS NULL THEN COALESCE(tb.mode,'') ELSE '' END,
            CASE WHEN p.owner_id IS NULL THEN COALESCE(tb.revision,0) ELSE 0 END
            `+subjectViewFrom+`
            LEFT JOIN account_training_permissions tr ON tr.owner_id=s.coder_user_id
            LEFT JOIN training_bindings tb ON tb.owner_id=s.coder_user_id
            LEFT JOIN student_services p ON p.owner_id=s.coder_user_id
            WHERE s.coder_user_id=$1 AND h.coder_user_id IS NOT NULL`, owner).Scan(fields...)
		if err != nil {
			return err
		}
		out.TrainingAllowance = model.JobAllowance(mode)
		if out.TrainingAccess.Mode == "" && out.TrainingAccess.Enabled {
			out.TrainingAccess.Mode = mode
			if mode == "" {
				out.TrainingAccess.Mode = "shared"
			}
		}
		out.Grants, err = grantsForSubject(ctx, tx, owner)
		return err
	})
	return out, err
}

// GPUAuthorization includes both training and workspace holds. It does not
// depend on a home volume, a registration or an academic role.
type GPUAuthorization struct {
	Account      engine.Account
	Grants       []model.Grant
	ChargedCards map[uuid.UUID]int
}

func (s *PG) GPUAuthorization(ctx context.Context, owner uuid.UUID) (GPUAuthorization, error) {
	var out GPUAuthorization
	err := s.readSnapshot(ctx, func(tx pgx.Tx) error {
		err := tx.QueryRow(ctx, `SELECT `+accountReadCols+`
            FROM subjects s JOIN budgets b USING (coder_user_id) JOIN ledger l USING (coder_user_id)
            WHERE s.coder_user_id=$1`, owner).Scan(accountFields(&out.Account)...)
		if err != nil {
			return err
		}
		out.Grants, err = grantsForSubject(ctx, tx, owner)
		if err != nil {
			return err
		}
		// A mixed reservation also uses permanent cards. Preserve the split
		// made under the owner lock, even if the base budget changes later.
		out.ChargedCards, err = scanGrantCounts(tx.Query(ctx, `
            SELECT h.grant_id, SUM(CASE WHEN g.gpu_scope='tier_extra' THEN h.extra_gpu_cards
                                       ELSE h.gpu_standard+h.gpu_premium END)
            FROM live_card_holds h JOIN grants g ON g.id=h.grant_id AND g.subject_id=h.subject_id
            WHERE h.subject_id=$1
            GROUP BY h.grant_id`, owner))
		return err
	})
	return out, err
}
