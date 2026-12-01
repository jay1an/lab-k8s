package store

import (
	"context"
	"encoding/json"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

type StorageNode struct {
	Name     string `json:"name"`
	DiskPath string `json:"disk_path"`
}

type HomeStorageLocation struct {
	OwnerID    uuid.UUID
	VolumeName string
	Kind       string
	Nodes      []StorageNode
	ObservedAt time.Time
}

type HomeUsageObservation struct {
	OwnerID     uuid.UUID
	VolumeName  string
	BackendKind string
	UsedBytes   int64
	Source      string
	ObservedAt  time.Time
}

func (s *PG) GetHomeStorageLocation(ctx context.Context, owner uuid.UUID, volume string) (*HomeStorageLocation, error) {
	var l HomeStorageLocation
	var raw []byte
	err := s.pool.QueryRow(ctx, `SELECT owner_id,volume_name,kind,nodes,observed_at
		FROM home_storage_locations WHERE owner_id=$1 AND volume_name=$2`, owner, volume).Scan(
		&l.OwnerID, &l.VolumeName, &l.Kind, &raw, &l.ObservedAt)
	if err == pgx.ErrNoRows {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if json.Unmarshal(raw, &l.Nodes) != nil {
		return nil, ErrNotFound
	}
	return &l, nil
}

func (s *PG) SaveHomeStorageLocation(ctx context.Context, l HomeStorageLocation, now time.Time) error {
	raw, err := json.Marshal(l.Nodes)
	if err != nil {
		return err
	}
	_, err = s.pool.Exec(ctx, `INSERT INTO home_storage_locations
		(owner_id,volume_name,kind,nodes,observed_at,updated_at) VALUES ($1,$2,$3,$4,$5,$6)
		ON CONFLICT (owner_id,volume_name) DO UPDATE SET kind=EXCLUDED.kind,nodes=EXCLUDED.nodes,
		observed_at=EXCLUDED.observed_at,updated_at=EXCLUDED.updated_at
		WHERE EXCLUDED.observed_at > home_storage_locations.observed_at`,
		l.OwnerID, l.VolumeName, l.Kind, raw, l.ObservedAt, now)
	return err
}

func (s *PG) GetHomeUsageObservation(ctx context.Context, owner uuid.UUID, volume string) (*HomeUsageObservation, error) {
	var o HomeUsageObservation
	err := s.pool.QueryRow(ctx, `SELECT owner_id,volume_name,backend_kind,used_bytes,source,observed_at
		FROM home_usage_observations WHERE owner_id=$1 AND volume_name=$2`, owner, volume).Scan(
		&o.OwnerID, &o.VolumeName, &o.BackendKind, &o.UsedBytes, &o.Source, &o.ObservedAt)
	if err == pgx.ErrNoRows {
		return nil, ErrNotFound
	}
	return &o, err
}

func (s *PG) SaveHomeUsageObservation(ctx context.Context, o HomeUsageObservation, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO home_usage_observations
		(owner_id,volume_name,backend_kind,used_bytes,source,observed_at,updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7)
		ON CONFLICT (owner_id,volume_name) DO UPDATE SET backend_kind=EXCLUDED.backend_kind,
		used_bytes=EXCLUDED.used_bytes,source=EXCLUDED.source,observed_at=EXCLUDED.observed_at,
		updated_at=EXCLUDED.updated_at
		WHERE EXCLUDED.observed_at > home_usage_observations.observed_at`,
		o.OwnerID, o.VolumeName, o.BackendKind, o.UsedBytes, o.Source, o.ObservedAt, now)
	return err
}

// SaveHomeObservations validates both rows in one transaction; either write
// failing leaves neither observation changed.
func (s *PG) SaveHomeObservations(ctx context.Context, loc *HomeStorageLocation, usage *HomeUsageObservation, now time.Time) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if loc != nil {
		raw, err := json.Marshal(loc.Nodes)
		if err != nil {
			return err
		}
		if _, err := tx.Exec(ctx, `INSERT INTO home_storage_locations
			(owner_id,volume_name,kind,nodes,observed_at,updated_at) VALUES ($1,$2,$3,$4,$5,$6)
			ON CONFLICT (owner_id,volume_name) DO UPDATE SET kind=EXCLUDED.kind,nodes=EXCLUDED.nodes,
			observed_at=EXCLUDED.observed_at,updated_at=EXCLUDED.updated_at
			WHERE EXCLUDED.observed_at > home_storage_locations.observed_at`,
			loc.OwnerID, loc.VolumeName, loc.Kind, raw, loc.ObservedAt, now); err != nil {
			return err
		}
	}
	if usage != nil {
		if _, err := tx.Exec(ctx, `INSERT INTO home_usage_observations
			(owner_id,volume_name,backend_kind,used_bytes,source,observed_at,updated_at)
			VALUES ($1,$2,$3,$4,$5,$6,$7)
			ON CONFLICT (owner_id,volume_name) DO UPDATE SET backend_kind=EXCLUDED.backend_kind,
			used_bytes=EXCLUDED.used_bytes,source=EXCLUDED.source,observed_at=EXCLUDED.observed_at,
			updated_at=EXCLUDED.updated_at
			WHERE EXCLUDED.observed_at > home_usage_observations.observed_at`,
			usage.OwnerID, usage.VolumeName, usage.BackendKind, usage.UsedBytes, usage.Source, usage.ObservedAt, now); err != nil {
			return err
		}
	}
	return tx.Commit(ctx)
}
