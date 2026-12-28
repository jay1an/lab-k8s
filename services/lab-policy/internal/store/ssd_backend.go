package store

import (
	"context"
	"errors"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

type SSDBackend struct {
	BackendID, Node, Mountpoint, StorageRoot, BackupProfileID string
	NFSServer, NFSPath                                        string
	FilesystemUUID                                            uuid.UUID
	UID, GID, ProjectID                                       int
	InodeLimit                                                int64
	CapacityBytes, CommittedBytes                             int64
	Verified                                                  bool
}

func (s *PG) RegisterSSDBackend(ctx context.Context, b SSDBackend, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO ssd_backends
		(backend_id,node,mountpoint,storage_root,filesystem_uuid,uid,gid,project_id,inode_limit,
		 backup_profile_id,nfs_server,nfs_path,capacity_bytes,committed_bytes,verified,updated_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
		ON CONFLICT (backend_id) DO UPDATE SET node=$2,mountpoint=$3,storage_root=$4,
		filesystem_uuid=$5,uid=$6,gid=$7,project_id=$8,inode_limit=$9,backup_profile_id=$10,
		nfs_server=$11,nfs_path=$12,capacity_bytes=$13,verified=$15,updated_at=$16`,
		b.BackendID, b.Node, b.Mountpoint, b.StorageRoot, b.FilesystemUUID, b.UID, b.GID, b.ProjectID,
		b.InodeLimit, b.BackupProfileID, b.NFSServer, b.NFSPath, b.CapacityBytes, b.CommittedBytes, b.Verified, now)
	return err
}

func (s *PG) GetSSDBackend(ctx context.Context, id string) (*SSDBackend, error) {
	var b SSDBackend
	err := s.pool.QueryRow(ctx, `SELECT backend_id,node,mountpoint,storage_root,filesystem_uuid,uid,gid,
		project_id,inode_limit,backup_profile_id,nfs_server,nfs_path,capacity_bytes,committed_bytes,verified
		FROM ssd_backends WHERE backend_id=$1`, id).Scan(&b.BackendID, &b.Node, &b.Mountpoint, &b.StorageRoot,
		&b.FilesystemUUID, &b.UID, &b.GID, &b.ProjectID, &b.InodeLimit, &b.BackupProfileID, &b.NFSServer, &b.NFSPath, &b.CapacityBytes, &b.CommittedBytes, &b.Verified)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &b, err
}

func (s *PG) SSDBackendForSpace(ctx context.Context, spaceID uuid.UUID) (*SSDBackend, error) {
	var backendID string
	if err := s.pool.QueryRow(ctx, `SELECT backend_id FROM ssd_spaces WHERE space_id=$1`, spaceID).Scan(&backendID); err != nil {
		return nil, err
	}
	if backendID == "" {
		return nil, ErrNotFound
	}
	return s.GetSSDBackend(ctx, backendID)
}

func (s *PG) RenewSSDTask(ctx context.Context, id uuid.UUID, owner uuid.UUID, revision int64, attempt int, lease uuid.UUID, worker string, now time.Time) (*model.SSDTask, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var taskOwner uuid.UUID
	var taskRevision int64
	var taskAttempt int
	var taskLease *uuid.UUID
	var taskWorker, status string
	var until *time.Time
	err = tx.QueryRow(ctx, `SELECT owner_id,revision,attempt,lease_id,worker_id,status,lease_until FROM ssd_tasks WHERE task_id=$1 FOR UPDATE`, id).
		Scan(&taskOwner, &taskRevision, &taskAttempt, &taskLease, &taskWorker, &status, &until)
	if err != nil {
		return nil, err
	}
	if taskOwner != owner || taskRevision != revision || taskAttempt != attempt || taskLease == nil || *taskLease != lease || taskWorker != worker || status != "LEASED" || until == nil || !now.Before(*until) {
		return nil, model.NewError(model.CodeConflict, "SSD task lease is not renewable")
	}
	newUntil := now.Add(5 * time.Minute)
	if _, err := tx.Exec(ctx, `UPDATE ssd_tasks SET lease_until=$2,updated_at=$1 WHERE task_id=$3`, now, newUntil, id); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDTask(ctx, id)
}

func (s *PG) ReportSSDBinding(ctx context.Context, spaceID, owner uuid.UUID, revision int64, ready bool, now time.Time) (*model.SSDSpace, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var currentRevision int64
	var backendReady bool
	if err := tx.QueryRow(ctx, `SELECT revision,backend_ready FROM ssd_spaces WHERE space_id=$1 AND owner_id=$2 FOR UPDATE`, spaceID, owner).
		Scan(&currentRevision, &backendReady); err != nil {
		return nil, err
	}
	if currentRevision != revision {
		return nil, model.NewError(model.CodeConflict, "SSD binding revision is stale")
	}
	status := "PROVISIONING"
	if ready && backendReady {
		status = "READY"
	}
	if _, err := tx.Exec(ctx, `UPDATE ssd_spaces SET binding_ready=$2,status=$3,updated_at=$4 WHERE space_id=$1`, spaceID, ready, status, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDSpace(ctx, owner)
}

func (s *PG) RegisterSSDIdentity(ctx context.Context, owner uuid.UUID, backendID string, uid, gid, project int, now time.Time) error {
	if owner == uuid.Nil || backendID == "" || !validStorageID(uid) || !validStorageID(gid) || !validProjectID(project) {
		return model.NewError(model.CodeValidationFailed, "a backend, owner and unified POSIX/project identity are required")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if _, err = lockSubjectTx(ctx, tx, owner); err != nil {
		return err
	}
	var root string
	err = tx.QueryRow(ctx, `SELECT storage_root FROM ssd_backends WHERE backend_id=$1 AND verified FOR SHARE`, backendID).Scan(&root)
	if errors.Is(err, pgx.ErrNoRows) {
		return model.NewError(model.CodeConflict, "SSD backend is not verified")
	}
	if err != nil {
		return err
	}
	path := root + "/users/" + strings.ReplaceAll(owner.String(), "-", "")
	available, err := storageIdentityAvailable(ctx, tx, owner, uid, gid)
	if err != nil {
		return err
	}
	if !available {
		return identityConflict()
	}
	tag, err := tx.Exec(ctx, `INSERT INTO ssd_identities (backend_id,owner_id,uid,gid,project_id,storage_path)
		VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING`, backendID, owner, uid, gid, project, path)
	if err != nil {
		return err
	}
	if tag.RowsAffected() == 0 {
		var match bool
		err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM ssd_identities WHERE backend_id=$1 AND owner_id=$2
			AND uid=$3 AND gid=$4 AND project_id=$5 AND storage_path=$6)`, backendID, owner, uid, gid, project, path).Scan(&match)
		if err != nil {
			return err
		}
		if !match {
			return identityConflict()
		}
	}
	return tx.Commit(ctx)
}

type SSDBindingEvidence struct {
	OwnerID           uuid.UUID `json:"owner_id"`
	Revision          int64     `json:"revision"`
	PV                string    `json:"pv"`
	Claim             string    `json:"claim"`
	PVUID             uuid.UUID `json:"pv_uid"`
	PVCUID            uuid.UUID `json:"pvc_uid"`
	ClaimRefUID       uuid.UUID `json:"claim_ref_uid"`
	ClaimRefName      string    `json:"claim_ref_name"`
	ClaimRefNamespace string    `json:"claim_ref_namespace"`
	Server            string    `json:"server"`
	Share             string    `json:"share"`
	CapacityBytes     int64     `json:"capacity_bytes"`
	Bound             bool      `json:"bound"`
	Ready             bool      `json:"ready"`
}

func (s *PG) ReportSSDBindingEvidence(ctx context.Context, spaceID uuid.UUID, ev SSDBindingEvidence, now time.Time) (*model.SSDSpace, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var owner uuid.UUID
	var revision int64
	var backendReady bool
	var claim, pv, namespace, backendID, storagePath string
	if err := tx.QueryRow(ctx, `SELECT owner_id,revision,backend_ready,claim,pv_name,namespace,backend_id,storage_path FROM ssd_spaces WHERE space_id=$1 FOR UPDATE`, spaceID).
		Scan(&owner, &revision, &backendReady, &claim, &pv, &namespace, &backendID, &storagePath); err != nil {
		return nil, err
	}
	if ev.OwnerID != owner || ev.Revision != revision {
		return nil, model.NewError(model.CodeConflict, "SSD binding owner/revision is stale")
	}
	ready := false
	if ev.Ready {
		var node, root, server string
		if err := tx.QueryRow(ctx, `SELECT node,storage_root,nfs_server FROM ssd_backends WHERE backend_id=$1`, backendID).Scan(&node, &root, &server); err != nil {
			return nil, err
		}
		if !ev.Bound || ev.PV != pv || ev.Claim != claim || ev.ClaimRefName != claim || ev.ClaimRefNamespace != namespace ||
			ev.PVUID == uuid.Nil || ev.PVCUID == uuid.Nil || ev.ClaimRefUID != ev.PVCUID ||
			ev.CapacityBytes < 0 || ev.Server != server || ev.Share != storagePath {
			return nil, model.NewError(model.CodeConflict, "SSD binding evidence is incomplete or does not match the registered space/backend")
		}
		var desired *int64
		if err := tx.QueryRow(ctx, `SELECT desired_bytes FROM ssd_spaces WHERE space_id=$1`, spaceID).Scan(&desired); err != nil {
			return nil, err
		}
		if desired == nil || ev.CapacityBytes < *desired {
			return nil, model.NewError(model.CodeConflict, "bound capacity is below the desired SSD size")
		}
		ready = true
	}
	status := "PROVISIONING"
	if ready && backendReady {
		status = "READY"
	} else if !backendReady {
		status = "PENDING"
	}
	if _, err := tx.Exec(ctx, `UPDATE ssd_spaces SET binding_ready=$2,status=$3,updated_at=$4 WHERE space_id=$1`, spaceID, ready, status, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDSpace(ctx, owner)
}
