package store

import (
	"context"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
)

type HomeDiskObservation struct {
	OwnerID        uuid.UUID
	VolumeName     string
	TotalBytes     int64
	UsedBytes      int64
	AvailableBytes int64
	ObservedAt     time.Time
	Source         string
}

func (s *PG) LatestHomeDiskObservation(ctx context.Context, owner uuid.UUID, volume string) (*HomeDiskObservation, error) {
	var o HomeDiskObservation
	err := s.pool.QueryRow(ctx, `SELECT owner_id,volume_name,total_bytes,used_bytes,available_bytes,observed_at,source
		FROM home_disk_observations WHERE owner_id=$1 AND volume_name=$2`, owner, volume).Scan(
		&o.OwnerID, &o.VolumeName, &o.TotalBytes, &o.UsedBytes, &o.AvailableBytes, &o.ObservedAt, &o.Source)
	if err == pgx.ErrNoRows {
		return nil, ErrNotFound
	}
	return &o, err
}

// SaveHomeDiskObservation inserts a validated observation and only replaces an
// older one. Out-of-order samples are no-ops.
func (s *PG) SaveHomeDiskObservation(ctx context.Context, o HomeDiskObservation, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO home_disk_observations
		(owner_id,volume_name,total_bytes,used_bytes,available_bytes,observed_at,source,updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
		ON CONFLICT (owner_id,volume_name) DO UPDATE SET
		total_bytes=EXCLUDED.total_bytes, used_bytes=EXCLUDED.used_bytes,
		available_bytes=EXCLUDED.available_bytes, observed_at=EXCLUDED.observed_at,
		source=EXCLUDED.source, updated_at=EXCLUDED.updated_at
		WHERE EXCLUDED.observed_at > home_disk_observations.observed_at`,
		o.OwnerID, o.VolumeName, o.TotalBytes, o.UsedBytes, o.AvailableBytes, o.ObservedAt, o.Source, now)
	return err
}
