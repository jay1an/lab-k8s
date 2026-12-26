package store

import (
	"context"
	"errors"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Keep the projection explicit: adding a private column to the table must
// not add it to the read model. Column names match EnvironmentVersion.
const environmentVersions = `SELECT version_id, environment_id, version_label, status, status_reason, image_ref,
    python_version, cuda_version, pytorch_version, ide_version, agent_versions, build_evidence,
    verification_evidence, coder_template_id, coder_template_version_id, published_at, created_at,
    updated_at, creation_options FROM environment_versions`

// Some older versions have JSON null for agent_versions or creation_options.
func normalizeVersion(v *model.EnvironmentVersion) {
	if v.AgentVersions == nil {
		v.AgentVersions = map[string]string{}
	}
	if v.CreationOptions == nil {
		v.CreationOptions = []model.CreationOption{}
	}
}

// Observe the whole catalog through a single statement, including empty
// environments. Never hold one connection while acquiring another for versions.
func (s *PG) readEnvironments(ctx context.Context, id *string, includeAll bool) ([]model.Environment, error) {
	rows, err := s.pool.Query(ctx, `
        SELECT e.environment_id, e.name, e.series, e.description, e.created_at, e.updated_at,
               COALESCE(jsonb_agg(to_jsonb(v) ORDER BY v.created_at,v.version_id)
                   FILTER (WHERE v.version_id IS NOT NULL), '[]'::jsonb)
        FROM environments e
        LEFT JOIN (`+environmentVersions+`) v
            ON e.environment_id=v.environment_id AND ($1 OR v.status='published')
        WHERE $2::text IS NULL OR e.environment_id=$2
        GROUP BY e.environment_id ORDER BY e.environment_id`, includeAll, id)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(rows, func(row pgx.CollectableRow) (model.Environment, error) {
		var e model.Environment
		err := row.Scan(&e.EnvironmentID, &e.Name, &e.Series, &e.Description, &e.CreatedAt, &e.UpdatedAt, &e.Versions)
		for i := range e.Versions {
			normalizeVersion(&e.Versions[i])
		}
		return e, err
	})
}

func (s *PG) ListEnvironments(ctx context.Context, includeAll bool) ([]model.Environment, error) {
	return s.readEnvironments(ctx, nil, includeAll)
}

func (s *PG) GetEnvironment(ctx context.Context, id string, includeAll bool) (*model.Environment, error) {
	envs, err := s.readEnvironments(ctx, &id, includeAll)
	if err != nil {
		return nil, err
	}
	if len(envs) == 0 {
		return nil, ErrNotFound
	}
	return &envs[0], nil
}

func (s *PG) GetVersion(ctx context.Context, envID string, versionID uuid.UUID) (*model.EnvironmentVersion, error) {
	var v model.EnvironmentVersion
	err := s.pool.QueryRow(ctx, `SELECT to_jsonb(v) FROM (`+environmentVersions+`) v
        WHERE environment_id=$1 AND version_id=$2`, envID, versionID).Scan(&v)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	normalizeVersion(&v)
	return &v, nil
}
