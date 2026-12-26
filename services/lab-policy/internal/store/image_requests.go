package store

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

func (s *PG) CreateImageRequest(ctx context.Context, r model.ImageRequest, now time.Time) (*model.ImageRequest, error) {
	pkgs, _ := json.Marshal(r.Packages)
	urls, _ := json.Marshal(r.ReferenceURLs)
	_, err := s.pool.Exec(ctx, `INSERT INTO image_requests
		(request_id,requester_id,status,purpose,base_environment,packages,gpu_required,nvcc_required,
		 reference_urls,related_environment_id,created_at,updated_at)
		VALUES ($1,$2,'pending',$3,$4,$5,$6,$7,$8,$9,$10,$10)`,
		r.RequestID, r.RequesterID, r.Purpose, r.BaseEnvironment, pkgs, r.GPURequired, r.NVCCRequired, urls, r.RelatedEnvironmentID, now)
	if err != nil {
		return nil, err
	}
	return s.GetImageRequest(ctx, r.RequestID)
}

func scanImageRequest(row pgx.Row) (model.ImageRequest, error) {
	var r model.ImageRequest
	var pkgs, urls []byte
	err := row.Scan(&r.RequestID, &r.RequesterID, &r.Status, &r.Purpose, &r.BaseEnvironment, &pkgs,
		&r.GPURequired, &r.NVCCRequired, &urls, &r.RelatedEnvironmentID, &r.AdminReason,
		&r.DeliveredEnvironmentVersionID, &r.CreatedAt, &r.UpdatedAt)
	if err == nil {
		_ = json.Unmarshal(pkgs, &r.Packages)
		_ = json.Unmarshal(urls, &r.ReferenceURLs)
	}
	return r, err
}

func (s *PG) GetImageRequest(ctx context.Context, id uuid.UUID) (*model.ImageRequest, error) {
	row := s.pool.QueryRow(ctx, `SELECT request_id,requester_id,status,purpose,base_environment,packages,
		gpu_required,nvcc_required,reference_urls,related_environment_id,admin_reason,
		delivered_environment_version_id,created_at,updated_at FROM image_requests WHERE request_id=$1`, id)
	r, err := scanImageRequest(row)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &r, nil
}

func (s *PG) ListImageRequests(ctx context.Context, owner *uuid.UUID) ([]model.ImageRequest, error) {
	q := `SELECT request_id,requester_id,status,purpose,base_environment,packages,gpu_required,nvcc_required,
		reference_urls,related_environment_id,admin_reason,delivered_environment_version_id,created_at,updated_at
		FROM image_requests`
	args := []any{}
	if owner != nil {
		q += ` WHERE requester_id=$1`
		args = append(args, *owner)
	}
	q += ` ORDER BY created_at DESC`
	rows, err := s.pool.Query(ctx, q, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.ImageRequest
	for rows.Next() {
		r, err := scanImageRequest(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, r)
	}
	return out, rows.Err()
}

func (s *PG) CancelImageRequest(ctx context.Context, id, owner uuid.UUID, now time.Time) (*model.ImageRequest, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var status string
	err = tx.QueryRow(ctx, `SELECT status FROM image_requests WHERE request_id=$1 AND requester_id=$2 FOR UPDATE`, id, owner).Scan(&status)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if status != "pending" && status != "reviewing" {
		return nil, model.NewError(model.CodeConflict, "only a pending request can be cancelled")
	}
	if _, err := tx.Exec(ctx, `UPDATE image_requests SET status='cancelled', updated_at=$2 WHERE request_id=$1`, id, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetImageRequest(ctx, id)
}

func (s *PG) ReviewImageRequest(ctx context.Context, id uuid.UUID, decision, reason string, now time.Time) (*model.ImageRequest, error) {
	status := "approved"
	if decision == "reject" {
		status = "rejected"
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var current string
	err = tx.QueryRow(ctx, `SELECT status FROM image_requests WHERE request_id=$1 FOR UPDATE`, id).Scan(&current)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if current != "pending" && current != "reviewing" {
		return nil, model.NewError(model.CodeConflict, "request is no longer awaiting review")
	}
	if _, err := tx.Exec(ctx, `UPDATE image_requests SET status=$2, admin_reason=$3, updated_at=$4 WHERE request_id=$1`, id, status, reason, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetImageRequest(ctx, id)
}

func (s *PG) ProgressImageRequest(ctx context.Context, id uuid.UUID, state, reason string, delivered *uuid.UUID, now time.Time) (*model.ImageRequest, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var current, base string
	err = tx.QueryRow(ctx, `SELECT status, base_environment FROM image_requests WHERE request_id=$1 FOR UPDATE`, id).Scan(&current, &base)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if current != "approved" && current != "building" && current != "testing" && current != "failed" {
		return nil, model.NewError(model.CodeConflict, "request is not in a buildable state")
	}
	if state == "available" {
		if delivered == nil {
			return nil, model.NewError(model.CodeValidationFailed, "available requires a delivered published version")
		}
		v, err := s.GetVersion(ctx, base, *delivered)
		if err != nil || v.Status != "published" {
			return nil, model.NewError(model.CodeConflict, "delivered version is not a published version of the requested environment")
		}
	}
	if _, err := tx.Exec(ctx, `UPDATE image_requests SET status=$2, admin_reason=$3,
		delivered_environment_version_id=$4, updated_at=$5 WHERE request_id=$1`, id, state, reason, delivered, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetImageRequest(ctx, id)
}
