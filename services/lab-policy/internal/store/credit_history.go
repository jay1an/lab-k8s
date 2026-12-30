package store

import (
	"context"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

// ReconcileCreditRuns handles an unavailable shadow table during a terminal
// transition. Require a durable end for the same owner and execution. Release
// the simulation hold and mark the item for review, without billing the time
// between the last observation and the recovery tick. Never invent a run.
func (s *PG) ReconcileCreditRuns(ctx context.Context) (int64, error) {
	tag, err := s.pool.Exec(ctx, `WITH ended AS (
	    SELECT c.source,c.run_id,COALESCE(r.released_at,t.finished_at) AS terminal
	    FROM gpu_credit_runs c
	    LEFT JOIN reservations r ON c.source='workspace' AND r.id=c.run_id
	        AND r.subject_id=c.owner_id AND r.workspace_id=c.workspace_id AND r.build_id=c.build_id
	    LEFT JOIN training_jobs t ON c.source='training' AND t.id=c.run_id AND t.owner_id=c.owner_id
	    WHERE c.closed_at IS NULL AND (r.released_at IS NOT NULL OR t.finished_at IS NOT NULL)
	    ORDER BY c.opened_at LIMIT 100
	)
	UPDATE gpu_credit_runs c SET outcome='unconfirmed',closed_at=GREATEST(c.opened_at,e.terminal)
	FROM ended e WHERE c.source=e.source AND c.run_id=e.run_id AND c.closed_at IS NULL`)
	return tag.RowsAffected(), err
}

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
