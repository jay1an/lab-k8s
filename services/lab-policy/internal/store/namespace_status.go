package store

import (
	"context"
	"encoding/json"
	"math"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

// NamespaceReady is the admission gate. A suspended namespace can be
// successfully reconciled but must not be used for a new workspace.
func (s *PG) NamespaceReady(ctx context.Context, id uuid.UUID) (bool, error) {
	var ready bool
	err := s.pool.QueryRow(ctx, `SELECT EXISTS (
        SELECT FROM namespace_status WHERE coder_user_id=$1 AND ready AND NOT suspended
    )`, id).Scan(&ready)
	return ready, err
}

// RecordNamespaceStatuses accepts one observation per member. The latest
// revision wins; a repeated revision can report failure or recovery. Sort
// writes by owner so overlapping batches acquire locks in the same order.
func (s *PG) RecordNamespaceStatuses(ctx context.Context, statuses []model.NamespaceStatusRow, now time.Time) (int, error) {
	current := make([]model.NamespaceStatusRow, 0, len(statuses))
	index := make(map[uuid.UUID]int, len(statuses))
	for _, st := range statuses {
		id := st.CoderUserID
		if id == uuid.Nil || st.Namespace != model.NamespaceFor(id) || st.Revision < 0 ||
			st.Applied < 0 || st.Applied > math.MaxInt32 || strings.ContainsRune(st.Message, 0) {
			continue
		}
		if i, ok := index[id]; ok {
			if st.Revision >= current[i].Revision {
				current[i] = st
			}
			continue
		}
		index[id] = len(current)
		current = append(current, st)
	}
	if len(current) == 0 {
		return 0, nil
	}
	payload, err := json.Marshal(current)
	if err != nil {
		return 0, err
	}

	// The readiness fields and the revision must advance together. An
	// unknown owner or delayed observation is counted as a rejected row.
	tag, err := s.pool.Exec(ctx, `
        INSERT INTO namespace_status AS saved
            (coder_user_id, namespace, ready, suspended, applied, revision, message, reported_at)
        SELECT r.user_id, r.namespace, r.ready, COALESCE(r.suspended,false),
               r.applied, r.revision, COALESCE(r.message,''), $2
        FROM jsonb_to_recordset($1::jsonb) AS r(
            user_id uuid, namespace text, ready boolean, suspended boolean,
            applied integer, revision bigint, message text)
        JOIN subjects s ON s.coder_user_id=r.user_id
        ORDER BY r.user_id
        ON CONFLICT (coder_user_id) DO UPDATE SET
            namespace=excluded.namespace, ready=excluded.ready, suspended=excluded.suspended,
            applied=excluded.applied, revision=excluded.revision, message=excluded.message,
            reported_at=excluded.reported_at
        WHERE excluded.revision>=saved.revision`, payload, now)
	if err != nil {
		return 0, err
	}
	return int(tag.RowsAffected()), nil
}

func (s *PG) UpsertNamespaceStatus(ctx context.Context, st model.NamespaceStatusRow, now time.Time) error {
	accepted, err := s.RecordNamespaceStatuses(ctx, []model.NamespaceStatusRow{st}, now)
	if err != nil {
		return err
	}
	if accepted == 0 {
		return ErrConflict
	}
	return nil
}
