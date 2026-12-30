package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/model"
)

// No job IDs, paths, commands or grant details belong in the roster. An
// administrator can request the existing statement for one selected account.
type CreditMember struct {
	CreditSummary
	Owner           uuid.UUID           `json:"coder_user_id"`
	Username        string              `json:"username"`
	DisplayName     string              `json:"display_name"`
	Role            string              `json:"academic_role,omitempty"`
	Status          model.AccountStatus `json:"status"`
	Admin           bool                `json:"is_admin"`
	Verification    bool                `json:"verification"`
	TrainingSeconds int64               `json:"training_card_seconds"`
	TrainingCount   int                 `json:"training_count"`
	Open            int                 `json:"open_count"`
	created         time.Time
}

// A student who has never entered the portal has no Coder UUID or bill.
type PendingStudent struct {
	Username    string `json:"username"`
	DisplayName string `json:"display_name"`
}

type CreditOverview struct {
	Period        string           `json:"period"`
	Current       string           `json:"current_period"`
	Simulated     bool             `json:"simulated"`
	AsOf          time.Time        `json:"as_of"`
	TrackingSince time.Time        `json:"tracking_since"`
	Items         []CreditMember   `json:"items"`
	Pending       []PendingStudent `json:"pending_students"`
}

// GPUCreditOverview uses one read-only, repeatable snapshot. The number of
// reads is independent of the number of students and statement pages. Keep
// only one run's spans in memory and return a single summary per account.
func (s *PG) GPUCreditOverview(ctx context.Context, period string, now time.Time) (CreditOverview, error) {
	v := CreditOverview{Current: credits.Month(now), Simulated: true, AsOf: now, Items: []CreditMember{}, Pending: []PendingStudent{}}
	var err error
	if v.Period, err = creditPeriod(period, v.Current); err != nil {
		return v, err
	}
	err = s.readSnapshot(ctx, func(tx pgx.Tx) error {
		// The ledger was introduced by migration 46. A partial first month
		// must not look like a full month of measured zero usage.
		if err := tx.QueryRow(ctx, "SELECT applied_at FROM schema_migrations WHERE version=46").Scan(&v.TrackingSince); err != nil {
			return err
		}
		if v.Period == v.Current {
			rows, err := tx.Query(ctx, `SELECT m.username,m.display_name
                FROM member_registrations m LEFT JOIN student_services p ON p.id=m.request_id
                WHERE m.academic_role='student' AND m.activated_at IS NOT NULL AND m.coder_user_id IS NULL
                    AND coalesce(p.retirement,'')='' ORDER BY m.username`)
			if err != nil {
				return err
			}
			v.Pending, err = pgx.CollectRows(rows, pgx.RowToStructByPos[PendingStudent])
			if err != nil {
				return err
			}
		}
		if err := v.readMembers(ctx, tx); err != nil {
			return err
		}
		byID := make(map[uuid.UUID]*CreditMember, len(v.Items))
		for i := range v.Items {
			row := &v.Items[i]
			byID[row.Owner] = row
		}
		var orphan bool
		err := readCreditRuns(ctx, tx, v.Period, nil, func(owner uuid.UUID, run credits.Run) {
			row := byID[owner]
			if row == nil {
				orphan = true
				return
			}
			item := run.Measure(now)
			row.add(item)
			if item.Source == "training" {
				row.TrainingSeconds += item.CardSeconds
				row.TrainingCount++
			}
			if run.Closed == nil {
				row.Open++
			}
		})
		if err != nil {
			return err
		}
		if orphan {
			return errors.New("GPU credit owner missing from roster")
		}
		visible := v.Items[:0]
		for _, row := range v.Items {
			if v.Period != v.Current && credits.Month(row.created) > v.Period && row.Count == 0 && row.Added == 0 {
				continue
			}
			row.finish()
			visible = append(visible, row)
		}
		v.Items = visible
		return nil
	})
	return v, err
}

func (v *CreditOverview) readMembers(ctx context.Context, tx pgx.Tx) error {
	rows, err := tx.Query(ctx, `SELECT s.coder_user_id,s.username,s.display_name,
        coalesce(m.academic_role,''),s.status,a.coder_user_id IS NOT NULL,s.created_at,`+creditAllowanceCols+`
        FROM subjects s LEFT JOIN budgets b USING (coder_user_id)
        LEFT JOIN member_registrations m USING (coder_user_id)
        LEFT JOIN platform_admins a USING (coder_user_id)
        ORDER BY s.username,s.coder_user_id`, v.Period, v.Current, DefaultMonthlyCredits)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var r CreditMember
		if err := rows.Scan(&r.Owner, &r.Username, &r.DisplayName, &r.Role, &r.Status, &r.Admin, &r.created, &r.Monthly, &r.Added); err != nil {
			return err
		}
		v.Items = append(v.Items, r)
	}
	return rows.Err()
}
