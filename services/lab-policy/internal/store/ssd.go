package store

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

const ssdSpaceCols = `space_id, owner_id, status, source_node, namespace, backend_id, backend_ready, binding_ready, claim, pv_name, storage_path, uid, gid, project_id,
	desired_bytes, effective_bytes, used_bytes, last_error_code, last_error_message,
	last_error_retryable, revision, created_at, updated_at`

func scanSSDSpace(row pgx.Row) (*model.SSDSpace, error) {
	var s model.SSDSpace
	err := row.Scan(&s.SpaceID, &s.OwnerID, &s.Status, &s.SourceNode, &s.Namespace, &s.BackendID, &s.BackendReady, &s.BindingReady, &s.Claim, &s.PVName, &s.StoragePath, &s.UID, &s.GID,
		&s.ProjectID, &s.DesiredBytes, &s.EffectiveBytes, &s.UsedBytes, &s.LastErrorCode,
		&s.LastErrorMessage, &s.LastErrorRetryable, &s.Revision, &s.CreatedAt, &s.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &s, err
}

func (s *PG) GetSSDSpace(ctx context.Context, owner uuid.UUID) (*model.SSDSpace, error) {
	return scanSSDSpace(s.pool.QueryRow(ctx, `SELECT `+ssdSpaceCols+` FROM ssd_spaces WHERE owner_id=$1`, owner))
}

func (s *PG) SetSSDDesired(ctx context.Context, owner, actor uuid.UUID, desired int64, now time.Time) (*model.SSDSpace, error) {
	if desired <= 0 {
		return nil, model.NewError(model.CodeValidationFailed, "desired_bytes must be positive")
	}
	const mib = int64(1 << 20)
	if desired > (int64(1<<63-1) - (mib - 1)) {
		return nil, model.NewError(model.CodeValidationFailed, "desired_bytes overflows")
	}
	desired = ((desired + mib - 1) / mib) * mib
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	if _, err := tx.Exec(ctx, `INSERT INTO subjects (coder_user_id, username, display_name, tier, is_admin, status, created_at, updated_at)
		VALUES ($1, $2, '', 'basic', false, 'active', $3, $3) ON CONFLICT DO NOTHING`, owner, owner.String(), now); err != nil {
		return nil, err
	}
	var spaceID uuid.UUID
	var used *int64
	var revision int64
	err = tx.QueryRow(ctx, `SELECT space_id, used_bytes, revision FROM ssd_spaces WHERE owner_id=$1 FOR UPDATE`, owner).Scan(&spaceID, &used, &revision)
	create := errors.Is(err, pgx.ErrNoRows)
	if err != nil && !create {
		return nil, err
	}
	if create {
		spaceID = uuid.New()
		var backendID, node, namespace, claim, pv string
		var uid, gid, project int
		err := tx.QueryRow(ctx, `SELECT backend_id,node,uid,gid,project_id FROM ssd_backends
			WHERE verified AND capacity_bytes-committed_bytes >= $1 ORDER BY backend_id FOR UPDATE LIMIT 1`, desired).
			Scan(&backendID, &node, &uid, &gid, &project)
		if err != nil {
			return nil, model.NewError(model.CodeConflict, "no verified SSD backend has enough uncommitted capacity")
		}
		if _, err := tx.Exec(ctx, `UPDATE ssd_backends SET committed_bytes=committed_bytes+$2,updated_at=$3 WHERE backend_id=$1`, backendID, desired, now); err != nil {
			return nil, err
		}
		namespace = model.NamespaceFor(owner)
		claim = "ssd-" + strings.ReplaceAll(spaceID.String(), "-", "")
		pv = claim
		var idUID, idGID, idProject int
		var storagePath string
		err = tx.QueryRow(ctx, `SELECT uid,gid,project_id,storage_path FROM ssd_identities
			WHERE backend_id=$1 AND owner_id=$2`, backendID, owner).Scan(&idUID, &idGID, &idProject, &storagePath)
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, model.NewError(model.CodeConflict, "no independent SSD identity is registered for this owner on the backend")
		} else if err != nil {
			return nil, err
		}
		if _, err := tx.Exec(ctx, `INSERT INTO ssd_spaces (space_id,owner_id,status,desired_bytes,backend_id,source_node,namespace,uid,gid,project_id,claim,pv_name,storage_path,created_at,updated_at)
			VALUES ($1,$2,'PENDING',$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$13)`, spaceID, owner, desired, backendID, node, namespace, idUID, idGID, idProject, claim, pv, storagePath, now); err != nil {
			return nil, err
		}
		if err := createSSDTaskTx(ctx, tx, spaceID, owner, "provision", &desired, "manual", 1, now); err != nil {
			return nil, err
		}
	} else {
		var oldDesired int64
		var backendID string
		if err := tx.QueryRow(ctx, `SELECT COALESCE(desired_bytes,0),backend_id FROM ssd_spaces WHERE space_id=$1 FOR UPDATE`, spaceID).Scan(&oldDesired, &backendID); err != nil {
			return nil, err
		}
		if desired < oldDesired {
			return nil, model.NewError(model.CodeConflict, "SSD shrink is not supported; keep the existing capacity")
		}
		if desired > oldDesired {
			if backendID == "" {
				return nil, model.NewError(model.CodeConflict, "SSD backend is not registered")
			}
			res, err := tx.Exec(ctx, `UPDATE ssd_backends SET committed_bytes=committed_bytes+$2,updated_at=$3
				WHERE backend_id=$1 AND capacity_bytes-committed_bytes >= $2`, backendID, desired-oldDesired, now)
			if err != nil {
				return nil, err
			}
			if res.RowsAffected() != 1 {
				return nil, model.NewError(model.CodeConflict, "SSD backend capacity would be exceeded; expansion rejected")
			}
		}
		revision++
		if _, err := tx.Exec(ctx, `UPDATE ssd_spaces SET desired_bytes=$2, status='PENDING', revision=$3, updated_at=$4
			WHERE space_id=$1`, spaceID, desired, revision, now); err != nil {
			return nil, err
		}
		if err := createSSDTaskTx(ctx, tx, spaceID, owner, "resize", &desired, "manual", revision, now); err != nil {
			return nil, err
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDSpace(ctx, owner)
}

func createSSDTaskTx(ctx context.Context, tx pgx.Tx, spaceID, owner uuid.UUID, op string, desired *int64, trigger string, revision int64, now time.Time) error {
	id := uuid.New()
	_, err := tx.Exec(ctx, `INSERT INTO ssd_tasks (task_id,space_id,owner_id,operation,status,desired_bytes,trigger,revision,created_at,updated_at)
		VALUES ($1,$2,$3,$4,'PENDING',$5,$6,$7,$8,$8)`, id, spaceID, owner, op, desired, trigger, revision, now)
	if isUniqueViolation(err) {
		return nil
	}
	return err
}

func (s *PG) ActiveSSDSyncTask(ctx context.Context, owner uuid.UUID) (*model.SSDTask, error) {
	return scanSSDTask(s.pool.QueryRow(ctx, `SELECT task_id,space_id,owner_id,operation,status,desired_bytes,lease_id,worker_id,
		attempt,revision,lease_until,trigger,source_snapshot_at,completed_at,error_code,error_message,created_at,updated_at
		FROM ssd_tasks WHERE owner_id=$1 AND operation='sync' AND status IN ('PENDING','LEASED')
		ORDER BY created_at DESC LIMIT 1`, owner))
}

func (s *PG) RetrySSDProvision(ctx context.Context, owner uuid.UUID, now time.Time) (*model.SSDTask, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var spaceID uuid.UUID
	var desired *int64
	var revision int64
	err = tx.QueryRow(ctx, `SELECT space_id, desired_bytes, revision FROM ssd_spaces WHERE owner_id=$1 FOR UPDATE`, owner).Scan(&spaceID, &desired, &revision)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, model.NewError(model.CodeConflict, "SSD space is not configured")
	}
	if err != nil {
		return nil, err
	}
	var active uuid.UUID
	if err := tx.QueryRow(ctx, `SELECT task_id FROM ssd_tasks WHERE space_id=$1 AND operation IN ('provision','resize') AND status IN ('PENDING','LEASED')`, spaceID).Scan(&active); err == nil {
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return s.GetSSDTask(ctx, active)
	} else if !errors.Is(err, pgx.ErrNoRows) {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE ssd_spaces SET status='PENDING', last_error_code='', last_error_message='', updated_at=$2 WHERE space_id=$1`, spaceID, now); err != nil {
		return nil, err
	}
	if err := createSSDTaskTx(ctx, tx, spaceID, owner, "resize", desired, "manual", revision, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.ActiveSSDProvisionTask(ctx, owner)
}

func (s *PG) ActiveSSDProvisionTask(ctx context.Context, owner uuid.UUID) (*model.SSDTask, error) {
	return scanSSDTask(s.pool.QueryRow(ctx, `SELECT task_id,space_id,owner_id,operation,status,desired_bytes,lease_id,worker_id,
		attempt,revision,lease_until,trigger,source_snapshot_at,completed_at,error_code,error_message,created_at,updated_at
		FROM ssd_tasks WHERE owner_id=$1 AND operation IN ('provision','resize') AND status IN ('PENDING','LEASED')
		ORDER BY created_at DESC LIMIT 1`, owner))
}

func (s *PG) GetSSDSyncSettings(ctx context.Context, owner uuid.UUID) (*model.SSDSyncSettings, error) {
	var st model.SSDSyncSettings
	err := s.pool.QueryRow(ctx, `SELECT owner_id,enabled,frequency,last_attempt_at,last_success_at,updated_at
		FROM ssd_sync_settings WHERE owner_id=$1`, owner).Scan(&st.OwnerID, &st.Enabled, &st.Frequency, &st.LastAttemptAt, &st.LastSuccessAt, &st.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return &model.SSDSyncSettings{OwnerID: owner, Frequency: "manual"}, nil
	}
	return &st, err
}

func (s *PG) SetSSDSyncSettings(ctx context.Context, owner uuid.UUID, enabled bool, frequency string, now time.Time) (*model.SSDSyncSettings, error) {
	switch frequency {
	case "manual", "hourly", "daily", "weekly":
	default:
		return nil, model.NewError(model.CodeValidationFailed, "invalid sync frequency")
	}
	_, err := s.pool.Exec(ctx, `INSERT INTO ssd_sync_settings (owner_id,enabled,frequency,updated_at) VALUES ($1,$2,$3,$4)
		ON CONFLICT (owner_id) DO UPDATE SET enabled=$2,frequency=$3,updated_at=$4`, owner, enabled, frequency, now)
	if err != nil {
		return nil, err
	}
	return s.GetSSDSyncSettings(ctx, owner)
}

func (s *PG) RequestSSDSync(ctx context.Context, owner uuid.UUID, trigger string, now time.Time) (*model.SSDTask, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var spaceID uuid.UUID
	var revision int64
	if err := tx.QueryRow(ctx, `SELECT space_id, revision FROM ssd_spaces WHERE owner_id=$1 AND status='READY'`, owner).Scan(&spaceID, &revision); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, model.NewError(model.CodeConflict, "SSD is not ready")
		}
		return nil, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO ssd_sync_settings (owner_id,enabled,frequency,updated_at) VALUES ($1,false,'manual',$2)
		ON CONFLICT (owner_id) DO NOTHING`, owner, now); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE ssd_sync_settings SET last_attempt_at=$2, updated_at=$2 WHERE owner_id=$1`, owner, now); err != nil {
		return nil, err
	}
	var active uuid.UUID
	if err := tx.QueryRow(ctx, `SELECT task_id FROM ssd_tasks WHERE space_id=$1 AND operation='sync'
		AND status IN ('PENDING','LEASED')`, spaceID).Scan(&active); err == nil {
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return s.GetSSDTask(ctx, active)
	} else if !errors.Is(err, pgx.ErrNoRows) {
		return nil, err
	}
	id := uuid.New()
	_, err = tx.Exec(ctx, `INSERT INTO ssd_tasks (task_id,space_id,owner_id,operation,status,trigger,revision,created_at,updated_at)
		VALUES ($1,$2,$3,'sync','PENDING',$4,$5,$6,$6)`, id, spaceID, owner, trigger, revision, now)
	if isUniqueViolation(err) {
		var existing uuid.UUID
		if e := tx.QueryRow(ctx, `SELECT task_id FROM ssd_tasks WHERE space_id=$1 AND operation='sync' AND status IN ('PENDING','LEASED')`, spaceID).Scan(&existing); e == nil {
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return s.GetSSDTask(ctx, existing)
		}
	}
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDTask(ctx, id)
}

func scanSSDTask(row pgx.Row) (*model.SSDTask, error) {
	var t model.SSDTask
	err := row.Scan(&t.TaskID, &t.SpaceID, &t.OwnerID, &t.Operation, &t.Status, &t.DesiredBytes, &t.LeaseID,
		&t.WorkerID, &t.Attempt, &t.Revision, &t.LeaseUntil, &t.Trigger, &t.SourceSnapshotAt, &t.CompletedAt,
		&t.ErrorCode, &t.ErrorMessage, &t.CreatedAt, &t.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	return &t, err
}
func (s *PG) GetSSDTask(ctx context.Context, id uuid.UUID) (*model.SSDTask, error) {
	return scanSSDTask(s.pool.QueryRow(ctx, `SELECT task_id,space_id,owner_id,operation,status,desired_bytes,lease_id,worker_id,
		attempt,revision,lease_until,trigger,source_snapshot_at,completed_at,error_code,error_message,created_at,updated_at
		FROM ssd_tasks WHERE task_id=$1`, id))
}

func (s *PG) ClaimSSDTask(ctx context.Context, worker string, now time.Time) (*model.SSDTask, error) {
	return s.ClaimSSDTaskScoped(ctx, worker, "", "", now)
}

func (s *PG) ClaimSSDTaskScoped(ctx context.Context, worker, backendID, node string, now time.Time) (*model.SSDTask, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var id uuid.UUID
	err = tx.QueryRow(ctx, `SELECT t.task_id FROM ssd_tasks t
		JOIN ssd_spaces s USING (space_id) JOIN ssd_backends b USING (backend_id)
		WHERE (t.status='PENDING' OR (t.status='LEASED' AND t.lease_until<$1))
		  AND ($2='' OR b.backend_id=$2) AND ($3='' OR b.node=$3)
		ORDER BY t.created_at LIMIT 1 FOR UPDATE OF t SKIP LOCKED`, now, backendID, node).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	lease := uuid.New()
	until := now.Add(5 * time.Minute)
	if _, err := tx.Exec(ctx, `UPDATE ssd_tasks SET status='LEASED',attempt=attempt+1,lease_id=$2,worker_id=$3,lease_until=$4,updated_at=$1
		WHERE task_id=$5`, now, lease, worker, until, id); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDTask(ctx, id)
}

func (s *PG) ReportSSDTask(ctx context.Context, id uuid.UUID, r model.SSDTaskReport, now time.Time) (*model.SSDTask, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var spaceID, owner uuid.UUID
	var operation, status, worker string
	var attempt int
	var lease *uuid.UUID
	var until *time.Time
	var taskRevision, spaceRevision int64
	if err := tx.QueryRow(ctx, `SELECT t.space_id,t.owner_id,t.operation,t.status,t.worker_id,t.attempt,t.lease_id,t.lease_until,t.revision,s.revision
		FROM ssd_tasks t JOIN ssd_spaces s USING (space_id) WHERE t.task_id=$1 FOR UPDATE OF t`, id).
		Scan(&spaceID, &owner, &operation, &status, &worker, &attempt, &lease, &until, &taskRevision, &spaceRevision); err != nil {
		return nil, err
	}
	if taskRevision != spaceRevision {
		return nil, model.NewError(model.CodeConflict, "the task configuration revision is stale")
	}
	if status == "READY" || status == "FAILED" {
		return s.GetSSDTask(ctx, id)
	}
	if r.OwnerID != owner || r.Revision != taskRevision {
		return nil, model.NewError(model.CodeConflict, "the report owner or configuration revision is stale")
	}
	if r.Attempt != attempt || lease == nil || *lease != r.LeaseID || worker != r.WorkerID || until == nil || !now.Before(*until) {
		return nil, model.NewError(model.CodeConflict, "stale or invalid SSD task report")
	}
	if r.Status == "READY" && operation != "sync" && (r.EffectiveBytes == nil || *r.EffectiveBytes <= 0) {
		return nil, model.NewError(model.CodeValidationFailed, "provision/resize READY requires effective_bytes")
	}
	if r.Status == "READY" && operation == "sync" {
		if r.BackupGeneration == "" || (r.ConsistencyMode != "live_file_copy" && r.ConsistencyMode != "snapshot") ||
			r.CompletedAt == nil || (r.ConsistencyMode == "snapshot" && r.SourceSnapshotAt == nil) {
			return nil, model.NewError(model.CodeValidationFailed, "sync READY requires a committed backup generation and consistency metadata")
		}
	}
	var backendReady bool
	if operation != "sync" && r.Status == "READY" {
		var ev struct {
			BackendID       string `json:"backend_id"`
			Node            string `json:"node"`
			Mountpoint      string `json:"mountpoint"`
			StorageRoot     string `json:"storage_root"`
			FilesystemUUID  string `json:"filesystem_uuid"`
			UID             int    `json:"uid"`
			GID             int    `json:"gid"`
			ProjectID       int    `json:"project_id"`
			QuotaBytes      int64  `json:"quota_bytes"`
			InodeLimit      int64  `json:"inode_limit"`
			ProjectReadback struct {
				ProjectID int  `json:"projectID"`
				Inherit   bool `json:"inherit"`
			} `json:"project_readback"`
			OwnerReadback struct {
				UID int `json:"uid"`
				GID int `json:"gid"`
			} `json:"owner_readback"`
			QuotaReadback struct {
				Blocks, SoftBlocks, Inodes, SoftInodes int64
			} `json:"quota_readback"`
			ExportState string `json:"export_state"`
		}
		if len(r.BackendEvidence) == 0 || json.Unmarshal(r.BackendEvidence, &ev) != nil {
			return nil, model.NewError(model.CodeValidationFailed, "READY requires a structured backend_evidence object")
		}
		var bNode, bMount, bRoot, bUUID string
		var bUID, bGID, bProject int
		if err := tx.QueryRow(ctx, `SELECT b.node,b.mountpoint,b.storage_root,b.filesystem_uuid,s.uid,s.gid,s.project_id
			FROM ssd_spaces s JOIN ssd_backends b USING (backend_id) WHERE s.space_id=$1`, spaceID).
			Scan(&bNode, &bMount, &bRoot, &bUUID, &bUID, &bGID, &bProject); err != nil {
			return nil, err
		}
		needBlocks := (*r.EffectiveBytes + 1023) / 1024
		if ev.BackendID != "" && ev.BackendID != backendRootID(tx, spaceID) {
			return nil, model.NewError(model.CodeConflict, "backend_evidence identifies another backend")
		}
		if ev.Node != bNode || ev.Mountpoint != bMount || ev.StorageRoot != bRoot || ev.FilesystemUUID != bUUID ||
			ev.UID != bUID || ev.GID != bGID || ev.ProjectID != bProject ||
			ev.ProjectReadback.ProjectID != bProject || !ev.ProjectReadback.Inherit ||
			ev.OwnerReadback.UID != bUID || ev.OwnerReadback.GID != bGID ||
			ev.QuotaBytes < *r.EffectiveBytes || ev.QuotaReadback.Blocks < needBlocks ||
			ev.QuotaReadback.SoftBlocks < needBlocks || (ev.InodeLimit > 0 && ev.QuotaReadback.Inodes < ev.InodeLimit) ||
			ev.ExportState != "READY" {
			return nil, model.NewError(model.CodeConflict, "backend_evidence readback does not match the registered backend/identity/limit")
		}
		backendReady = true
	}
	if _, err := tx.Exec(ctx, `UPDATE ssd_tasks SET status=$2,source_snapshot_at=$3,completed_at=COALESCE($4::timestamptz,$11),
		error_code=$5,error_message=$6,backup_generation=$7,consistency_mode=$8,files=$9,bytes=$10,updated_at=$11
		WHERE task_id=$1`, id, r.Status, r.SourceSnapshotAt, r.CompletedAt, r.ErrorCode, r.ErrorMessage,
		r.BackupGeneration, r.ConsistencyMode, r.Files, r.Bytes, now); err != nil {
		return nil, err
	}
	if r.Status == "READY" {
		if operation == "sync" {
			if r.CompletedAt == nil {
				return nil, model.NewError(model.CodeValidationFailed, "sync success requires the producer completion time")
			}
			if _, err := tx.Exec(ctx, `UPDATE ssd_sync_settings SET last_success_at=$2,updated_at=$3 WHERE owner_id=$1`, owner, *r.CompletedAt, now); err != nil {
				return nil, err
			}
		} else {
			if _, err := tx.Exec(ctx, `UPDATE ssd_spaces SET status='PROVISIONING',backend_ready=$2,effective_bytes=$3,used_bytes=$4,last_error_code='',last_error_message='',updated_at=$5
				WHERE space_id=$1`, spaceID, backendReady, r.EffectiveBytes, r.UsedBytes, now); err != nil {
				return nil, err
			}
		}
	} else if r.Status == "FAILED" && operation != "sync" {
		if _, err := tx.Exec(ctx, `UPDATE ssd_spaces SET status='FAILED',last_error_code=$2,last_error_message=$3,last_error_retryable=true,updated_at=$4 WHERE space_id=$1`,
			spaceID, r.ErrorCode, r.ErrorMessage, now); err != nil {
			return nil, err
		}
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetSSDTask(ctx, id)
}

func (s *PG) ListSSDTasks(ctx context.Context) ([]model.SSDTask, error) {
	rows, err := s.pool.Query(ctx, `SELECT task_id,space_id,owner_id,operation,status,desired_bytes,lease_id,worker_id,
		attempt,revision,lease_until,trigger,source_snapshot_at,completed_at,error_code,error_message,created_at,updated_at
		FROM ssd_tasks ORDER BY created_at DESC LIMIT 200`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []model.SSDTask
	for rows.Next() {
		t, err := scanSSDTask(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, *t)
	}
	return out, rows.Err()
}

func (s *PG) DueSSDSyncOwners(ctx context.Context, now time.Time) ([]uuid.UUID, error) {
	rows, err := s.pool.Query(ctx, `SELECT st.owner_id FROM ssd_sync_settings st
		JOIN ssd_spaces sp USING (owner_id)
		WHERE st.enabled AND st.frequency <> 'manual' AND sp.status='READY'
		  AND NOT EXISTS (SELECT 1 FROM ssd_tasks t WHERE t.owner_id=st.owner_id AND t.operation='sync'
		    AND t.status IN ('PENDING','LEASED'))
		  AND (st.last_attempt_at IS NULL OR st.last_attempt_at <
		    ($1::timestamptz - (CASE st.frequency
		      WHEN 'hourly' THEN interval '1 hour' WHEN 'daily' THEN interval '1 day'
		      WHEN 'weekly' THEN interval '7 days' ELSE interval '1 hour' END)))`, now)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []uuid.UUID
	for rows.Next() {
		var id uuid.UUID
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		out = append(out, id)
	}
	return out, rows.Err()
}

func backendRoot(tx pgx.Tx, backendID string) string {
	var root string
	_ = tx.QueryRow(context.Background(), `SELECT storage_root FROM ssd_backends WHERE backend_id=$1`, backendID).Scan(&root)
	return root
}

func backendRootID(tx pgx.Tx, spaceID uuid.UUID) string {
	var id string
	_ = tx.QueryRow(context.Background(), `SELECT backend_id FROM ssd_spaces WHERE space_id=$1`, spaceID).Scan(&id)
	return id
}
