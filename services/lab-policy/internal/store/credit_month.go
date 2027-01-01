package store

import (
	"context"
	"errors"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/model"
)

// An ordinary edit sets the standing allowance for this month and future
// months. Preserve the old month when reading a previous statement.
func saveAllowance(ctx context.Context, tx pgx.Tx, owner uuid.UUID, amount int, at time.Time) error {
	_, err := tx.Exec(ctx, `INSERT INTO gpu_credit_allowances(owner_id,period,monthly_credits) VALUES ($1,$2,$3)
        ON CONFLICT (owner_id,period) DO UPDATE SET monthly_credits=excluded.monthly_credits`, owner, credits.Month(at), amount)
	return err
}

type CreditAddition struct {
	ID      uuid.UUID `json:"request_id"`
	Period  string    `json:"period"`
	Credits int       `json:"credits"`
	Reason  string    `json:"reason"`
}

// The request UUID also protects a retry after a lost HTTP response or
// expiration of the generic idempotency cache. No grant or quota is edited.
func (s *PG) AddSimulationCredits(ctx context.Context, owner, actor uuid.UUID, in CreditAddition, now time.Time) error {
	if in.ID == uuid.Nil || !validCredits(in.Credits) || in.Credits == 0 || strings.TrimSpace(in.Reason) == "" ||
		utf8.RuneCountInString(in.Reason) > 500 || strings.ContainsRune(in.Reason, 0) {
		return model.NewError(model.CodeValidationFailed, "invalid credit addition")
	}
	return pgx.BeginFunc(ctx, s.pool, func(tx pgx.Tx) error {
		if err := requireActiveAdminTx(ctx, tx, actor); err != nil {
			return err
		}
		target, err := lockSubjectTx(ctx, tx, owner)
		if err != nil {
			return err
		}
		var match bool
		err = tx.QueryRow(ctx, `SELECT owner_id=$2 AND actor_id=$3 AND credits=$4 AND period=$5 AND reason=$6
            FROM gpu_credit_additions WHERE request_id=$1`, in.ID, owner, actor, in.Credits, in.Period, in.Reason).Scan(&match)
		if err == nil {
			if match {
				return nil
			}
			return model.NewError(model.CodeConflict, "credit request already processed")
		}
		if !errors.Is(err, pgx.ErrNoRows) {
			return err
		}
		if in.Period != credits.Month(now) {
			return model.NewError(model.CodeConflict, "credit month changed").WithDetail("reason", "month_changed")
		}
		control, err := readStudentControl(ctx, tx, owner)
		if err != nil {
			return err
		}
		if control.retiring || target.Status != model.AccountActive {
			return studentConflict("student_changed")
		}
		_, err = tx.Exec(ctx, `INSERT INTO gpu_credit_additions(request_id,owner_id,period,credits,actor_id,reason,created_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7)`, in.ID, owner, in.Period, in.Credits, actor, in.Reason, now)
		if isUniqueViolation(err) {
			return model.NewError(model.CodeConflict, "credit request already processed")
		}
		if err != nil {
			return err
		}
		return appendAuditTx(ctx, tx, model.AuditEvent{Action: "gpu_credit.add", ActorID: actor, SubjectID: &owner,
			ResourceType: "gpu_credit", ResourceID: in.ID.String(), Decision: "info", Reason: in.Reason, OccurredAt: now,
			NewState: map[string]any{"period": in.Period, "credits": in.Credits, "simulated": true}})
	})
}

// CreditSummary is shared by individual statements and the administrator's
// month view. Holds reduce availability but never count as actual use.
type CreditSummary struct {
	credits.Totals
	Monthly int64 `json:"monthly_credits"`
	Added   int64 `json:"extra_credits"`
	Balance int64 `json:"available_point_seconds"`
	Count   int   `json:"entry_count"`
	Review  int   `json:"review_count"`
}

func (s *CreditSummary) add(item credits.Entry) {
	s.Totals.Add(item.Totals)
	s.Count++
	if item.Review {
		s.Review++
	}
}

func (s *CreditSummary) finish() {
	s.Balance = (s.Monthly+s.Added)*3600 - s.Used - s.Held
}

// $1 is the requested month, $2 the current month and $3 the allowance
// before the first edit. Each addition is counted once, independently of
// how many executions or container lifetimes an owner had.
const creditAllowanceCols = `CASE WHEN $1::text=$2 THEN b.gpu_monthly_credits ELSE
    coalesce((SELECT monthly_credits FROM gpu_credit_allowances
        WHERE owner_id=b.coder_user_id AND period<=$1 ORDER BY period DESC LIMIT 1),$3::int) END,
    coalesce((SELECT sum(credits) FROM gpu_credit_additions WHERE owner_id=b.coder_user_id AND period=$1),0)`

type CreditStatement struct {
	CreditSummary
	Period    string          `json:"period"`
	Current   string          `json:"current_period"`
	Simulated bool            `json:"simulated"`
	Items     []credits.Entry `json:"items"`
	Next      string          `json:"next_cursor,omitempty"`
	Rates     map[string]int  `json:"points_per_hour"`
}

func creditPeriod(period, current string) (string, error) {
	if period == "" {
		return current, nil
	}
	if _, err := time.Parse("2006-01", period); err != nil || period > current {
		return "", model.NewError(model.CodeValidationFailed, "invalid ledger month")
	}
	return period, nil
}

// Stream one run at a time. Totals cover the full month on every page,
// even if the caller supplies a cursor copied from another account.
func (s *PG) GPUCredits(ctx context.Context, owner uuid.UUID, period, cursor string, now time.Time) (CreditStatement, error) {
	result := CreditStatement{Simulated: true, Current: credits.Month(now), Items: []credits.Entry{}, Rates: credits.Rates()}
	var err error
	if result.Period, err = creditPeriod(period, result.Current); err != nil {
		return result, err
	}
	var after time.Time
	var key uuid.UUID
	if cursor != "" {
		var err error
		after, key, err = decodeCursor(cursor)
		if err != nil {
			return result, model.NewError(model.CodeValidationFailed, "invalid ledger cursor")
		}
	}
	err = s.readSnapshot(ctx, func(tx pgx.Tx) error {
		err := tx.QueryRow(ctx, `SELECT `+creditAllowanceCols+` FROM budgets b WHERE coder_user_id=$4`,
			result.Period, result.Current, DefaultMonthlyCredits, owner).Scan(&result.Monthly, &result.Added)
		if err != nil {
			return err
		}
		return readCreditRuns(ctx, tx, result.Period, &owner, func(_ uuid.UUID, run credits.Run) {
			item := run.Measure(now)
			result.add(item)
			if cursor != "" && (run.Opened.After(after) || run.Opened.Equal(after) && run.ID.String() <= key.String()) {
				return
			}
			if len(result.Items) < 25 {
				result.Items = append(result.Items, item)
			} else if result.Next == "" {
				last := result.Items[len(result.Items)-1]
				result.Next = encodeCursor(last.AssignedAt, last.ID)
			}
		})
	})
	result.finish()
	return result, err
}

func readCreditRuns(ctx context.Context, tx pgx.Tx, period string, owner *uuid.UUID, visit func(uuid.UUID, credits.Run)) error {
	query := `SELECT r.owner_id,r.source,r.run_id,r.gpu_type_id,r.cards,r.rate_version,r.points_per_hour,
            r.opened_at,r.max_seconds,r.queue_seconds,r.closed_at,r.outcome,r.stop_at,
            s.started_at,s.confirmed_at,s.ended_at,r.node_count,COALESCE(s.node_rank,0)
        FROM gpu_credit_runs r LEFT JOIN gpu_credit_spans s USING(source,run_id)
        WHERE r.period=$1`
	args := []any{period}
	if owner != nil {
		query += " AND r.owner_id=$2"
		args = append(args, *owner)
	}
	rows, err := tx.Query(ctx, query+" ORDER BY r.owner_id,r.opened_at DESC,r.run_id,r.source,s.started_at", args...)
	if err != nil {
		return err
	}
	defer rows.Close()
	var current credits.Run
	var currentOwner uuid.UUID
	for rows.Next() {
		var r credits.Run
		var id uuid.UUID
		var start, through, end *time.Time
		var rank int
		if err = rows.Scan(&id, &r.Source, &r.ID, &r.GPUType, &r.Cards, &r.RateVersion, &r.PointsPerHour,
			&r.Opened, &r.MaxSeconds, &r.QueueSeconds, &r.Closed, &r.Outcome, &r.Stop, &start, &through, &end, &r.NodeCount, &rank); err != nil {
			return err
		}
		if current.Source != r.Source || current.ID != r.ID {
			if current.Source != "" {
				visit(currentOwner, current)
			}
			currentOwner, current = id, r
		}
		if start != nil && through != nil {
			spans := &current.Spans
			if rank == 1 {
				spans = &current.PeerSpans
			}
			*spans = append(*spans, credits.Span{Start: *start, Confirmed: *through, End: end})
		}
	}
	if current.Source != "" {
		visit(currentOwner, current)
	}
	return rows.Err()
}
