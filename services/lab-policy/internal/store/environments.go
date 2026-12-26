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

func (s *PG) ListGPUTypes(ctx context.Context) ([]model.GPUType, error) {
	return listGPUTypes(ctx, s.pool)
}

type gpuCatalog interface {
	Query(context.Context, string, ...any) (pgx.Rows, error)
}

func listGPUTypes(ctx context.Context, q gpuCatalog) ([]model.GPUType, error) {
	rows, err := q.Query(ctx, `SELECT type_id, vendor, product_name, memory_bytes, nominal_memory_bytes, visible_memory_bytes, tier, whole_card,
		schedulable, mixed_card_node, capacity_known, node_selectors_verified, total, available, node_selector, updated_at
		FROM gpu_types ORDER BY type_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.GPUType
	for rows.Next() {
		var g model.GPUType
		var selector []byte
		if err := rows.Scan(&g.TypeID, &g.Vendor, &g.ProductName, &g.MemoryBytes, &g.NominalMemoryBytes, &g.VisibleMemoryBytes, &g.Tier, &g.WholeCard,
			&g.Schedulable, &g.MixedCardNode, &g.CapacityKnown, &g.NodeSelectorsVerified, &g.Total, &g.Available, &selector, &g.UpdatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(selector, &g.NodeSelector)
		out = append(out, g)
	}
	return out, rows.Err()
}

func (s *PG) GetGPUType(ctx context.Context, id string) (*model.GPUType, error) {
	var g model.GPUType
	var selector []byte
	err := s.pool.QueryRow(ctx, `SELECT type_id, vendor, product_name, memory_bytes, nominal_memory_bytes, visible_memory_bytes, tier, whole_card,
		schedulable, mixed_card_node, capacity_known, node_selectors_verified, total, available, node_selector, updated_at
		FROM gpu_types WHERE type_id=$1`, id).Scan(&g.TypeID, &g.Vendor, &g.ProductName, &g.MemoryBytes, &g.NominalMemoryBytes, &g.VisibleMemoryBytes, &g.Tier,
		&g.WholeCard, &g.Schedulable, &g.MixedCardNode, &g.CapacityKnown, &g.NodeSelectorsVerified, &g.Total, &g.Available,
		&selector, &g.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	_ = json.Unmarshal(selector, &g.NodeSelector)
	return &g, nil
}

func (s *PG) ListEnvironments(ctx context.Context, includeAll bool) ([]model.Environment, error) {
	rows, err := s.pool.Query(ctx, `SELECT environment_id, name, series, description, created_at, updated_at
		FROM environments ORDER BY environment_id`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var envs []model.Environment
	for rows.Next() {
		var e model.Environment
		if err := rows.Scan(&e.EnvironmentID, &e.Name, &e.Series, &e.Description, &e.CreatedAt, &e.UpdatedAt); err != nil {
			return nil, err
		}
		vrows, err := s.pool.Query(ctx, `SELECT version_id, environment_id, version_label, status, status_reason, image_ref,
			python_version, cuda_version, pytorch_version, ide_version, agent_versions, build_evidence,
			verification_evidence, coder_template_id, coder_template_version_id, published_at, created_at, updated_at, creation_options
			FROM environment_versions WHERE environment_id=$1
			AND ($2 OR status='published') ORDER BY created_at`, e.EnvironmentID, includeAll)
		if err != nil {
			return nil, err
		}
		for vrows.Next() {
			v, err := scanVersion(vrows)
			if err != nil {
				vrows.Close()
				return nil, err
			}
			e.Versions = append(e.Versions, v)
		}
		vrows.Close()
		if e.Versions == nil {
			e.Versions = []model.EnvironmentVersion{}
		}
		envs = append(envs, e)
	}
	return envs, rows.Err()
}

func scanVersion(row pgx.Row) (model.EnvironmentVersion, error) {
	var v model.EnvironmentVersion
	var agents, options []byte
	err := row.Scan(&v.VersionID, &v.EnvironmentID, &v.VersionLabel, &v.Status, &v.StatusReason, &v.ImageRef,
		&v.PythonVersion, &v.CUDAVersion, &v.PyTorchVersion, &v.IDEVersion, &agents,
		&v.BuildEvidence, &v.VerificationEvidence, &v.CoderTemplateID,
		&v.CoderTemplateVersionID, &v.PublishedAt, &v.CreatedAt, &v.UpdatedAt, &options)
	if err == nil {
		_ = json.Unmarshal(agents, &v.AgentVersions)
		if v.AgentVersions == nil {
			v.AgentVersions = map[string]string{}
		}
		_ = json.Unmarshal(options, &v.CreationOptions)
		if v.CreationOptions == nil {
			v.CreationOptions = []model.CreationOption{}
		}
	}
	return v, err
}

func (s *PG) GetVersion(ctx context.Context, envID string, versionID uuid.UUID) (*model.EnvironmentVersion, error) {
	row := s.pool.QueryRow(ctx, `SELECT version_id, environment_id, version_label, status, status_reason, image_ref,
		python_version, cuda_version, pytorch_version, ide_version, agent_versions, build_evidence,
		verification_evidence, coder_template_id, coder_template_version_id, published_at, created_at, updated_at, creation_options
		FROM environment_versions WHERE environment_id=$1 AND version_id=$2`, envID, versionID)
	v, err := scanVersion(row)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &v, nil
}

func (s *PG) CreateEnvironment(ctx context.Context, id, name, series, description string, now time.Time) (*model.Environment, error) {
	_, err := s.pool.Exec(ctx, `INSERT INTO environments (environment_id,name,series,description,created_at,updated_at)
		VALUES ($1,$2,$3,$4,$5,$5)`, id, name, series, description, now)
	if isUniqueViolation(err) {
		return nil, model.NewError(model.CodeConflict, "environment already exists")
	}
	if err != nil {
		return nil, err
	}
	return s.GetEnvironment(ctx, id, true)
}

func (s *PG) GetEnvironment(ctx context.Context, id string, includeAll bool) (*model.Environment, error) {
	envs, err := s.ListEnvironments(ctx, includeAll)
	if err != nil {
		return nil, err
	}
	for i := range envs {
		if envs[i].EnvironmentID == id {
			return &envs[i], nil
		}
	}
	return nil, ErrNotFound
}

func (s *PG) CreateEnvironmentVersion(ctx context.Context, envID string, v model.EnvironmentVersion, now time.Time) (*model.EnvironmentVersion, error) {
	agents, _ := json.Marshal(v.AgentVersions)
	options, _ := json.Marshal(v.CreationOptions)
	_, err := s.pool.Exec(ctx, `INSERT INTO environment_versions
		(version_id,environment_id,version_label,status,image_ref,python_version,cuda_version,pytorch_version,
		 ide_version,agent_versions,build_evidence,verification_evidence,coder_template_id,
		 coder_template_version_id,created_at,updated_at,creation_options)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$15,$16)`,
		v.VersionID, envID, v.VersionLabel, v.Status, v.ImageRef, v.PythonVersion, v.CUDAVersion,
		v.PyTorchVersion, v.IDEVersion, agents, v.BuildEvidence, v.VerificationEvidence,
		v.CoderTemplateID, v.CoderTemplateVersionID, now, options)
	if isUniqueViolation(err) {
		return nil, model.NewError(model.CodeConflict, "environment version label already exists")
	}
	if err != nil {
		return nil, err
	}
	return s.GetVersion(ctx, envID, v.VersionID)
}

func (s *PG) PublishEnvironmentVersion(ctx context.Context, envID string, versionID uuid.UUID, now time.Time) (*model.EnvironmentVersion, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var status, statusReason, image, build, verify string
	var tpl, tplv *uuid.UUID
	err = tx.QueryRow(ctx, `SELECT status,status_reason,image_ref,build_evidence,verification_evidence,coder_template_id,coder_template_version_id
		FROM environment_versions WHERE environment_id=$1 AND version_id=$2 FOR UPDATE`, envID, versionID).
		Scan(&status, &statusReason, &image, &build, &verify, &tpl, &tplv)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if status != "draft" && status != "testing" {
		return nil, model.NewError(model.CodeConflict, "only draft/testing versions can be published")
	}
	if !digestRef(image) || build == "" || verify == "" || tpl == nil || tplv == nil {
		return nil, model.NewError(model.CodeConflict, "published version requires digest image, build/verification evidence and official template/version")
	}
	if _, err := tx.Exec(ctx, `UPDATE environment_versions SET status='published', published_at=$3, updated_at=$3
		WHERE environment_id=$1 AND version_id=$2`, envID, versionID, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetVersion(ctx, envID, versionID)
}

func (s *PG) SetEnvironmentVersionStatus(ctx context.Context, envID string, versionID uuid.UUID, status, reason string, now time.Time) (*model.EnvironmentVersion, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var current string
	err = tx.QueryRow(ctx, `SELECT status FROM environment_versions
		WHERE environment_id=$1 AND version_id=$2 FOR UPDATE`, envID, versionID).Scan(&current)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	allowed := (current == "published" && (status == "deprecated" || status == "revoked")) ||
		(current == "deprecated" && status == "revoked")
	if !allowed {
		return nil, model.NewError(model.CodeConflict, "only published versions can be deprecated or revoked; a deprecated version can still be revoked")
	}
	if _, err := tx.Exec(ctx, `UPDATE environment_versions SET status=$3, status_reason=$4, updated_at=$5
		WHERE environment_id=$1 AND version_id=$2`, envID, versionID, status, reason, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetVersion(ctx, envID, versionID)
}

func digestRef(ref string) bool {
	if len(ref) < 72 {
		return false
	}
	for i := 0; i+1 < len(ref); i++ {
		if ref[i] == '@' && len(ref[i+1:]) == 71 && ref[i+1:i+8] == "sha256:" {
			return true
		}
	}
	return false
}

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
