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
