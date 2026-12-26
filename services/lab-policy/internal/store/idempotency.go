package store

import (
	"context"
	"errors"

	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// IdempotencyLookup returns a stored response for a replay key. A key reused
// with a different method, path or body is a hard conflict.
func (s *PG) IdempotencyLookup(ctx context.Context, key, method, path, bodyHash string) (int, []byte, error) {
	var status int
	var body []byte
	var m, p, bh string
	err := s.pool.QueryRow(ctx, `SELECT method, path, body_hash, status, response FROM idempotency_keys WHERE key=$1`, key).
		Scan(&m, &p, &bh, &status, &body)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, nil, ErrNotFound
	}
	if err != nil {
		return 0, nil, err
	}
	if m != method || p != path || bh != bodyHash {
		return 0, nil, model.NewError(model.CodeIdempotencyMismatch,
			"this idempotency key was used for a different request")
	}
	return status, body, nil
}

// IdempotencyStore persists the first response for a replay key.
func (s *PG) IdempotencyStore(ctx context.Context, key, method, path, bodyHash string, status int, response []byte) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO idempotency_keys (key, method, path, body_hash, status, response)
		VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (key) DO NOTHING`, key, method, path, bodyHash, status, response)
	return err
}
