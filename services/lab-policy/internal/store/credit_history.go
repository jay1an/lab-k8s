package store

import (
	"context"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

// StopCandidate ties a released reservation to the exact Coder start build.
// No account or reservation lock is held during the history lookup.
type StopCandidate struct {
	ID, Owner, Workspace, Build uuid.UUID
	Opened, Closed              time.Time
}

func (s *PG) PendingCreditStops(ctx context.Context) ([]StopCandidate, error) {
	rows, err := s.pool.Query(ctx, `SELECT run_id,owner_id,workspace_id,build_id,opened_at,closed_at
        FROM gpu_credit_runs WHERE source='workspace' AND outcome='stopped'
          AND stop_at IS NULL AND stop_checks<5 ORDER BY closed_at LIMIT 8`)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(rows, pgx.RowToStructByPos[StopCandidate])
}

func (s *PG) RecordCreditStop(ctx context.Context, c StopCandidate, at *time.Time) error {
	_, err := s.pool.Exec(ctx, `UPDATE gpu_credit_runs SET stop_at=$3,stop_checks=stop_checks+1
        WHERE source='workspace' AND outcome='stopped' AND run_id=$1 AND build_id=$2
          AND stop_at IS NULL AND stop_checks<5
          AND ($3::timestamptz IS NULL OR $3 BETWEEN opened_at AND closed_at)`, c.ID, c.Build, at)
	return err
}
