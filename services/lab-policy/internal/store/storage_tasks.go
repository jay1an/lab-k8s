package store

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// enforceValues are the only quota mechanisms accepted as Ready evidence.
var enforceValues = map[string]bool{
	"project-quota": true, "filesystem-quota": true,
	"project_quota": true, "filesystem_quota": true,
}

var exportStates = map[string]bool{"READY": true, "STATIC": true}

// receipt is the normalized, persisted form of a terminal report. Two reports
// are the same result only when every identity and evidence field matches.
type receipt struct {
	TaskID             uuid.UUID             `json:"task_id"`
	CoderUserID        uuid.UUID             `json:"coder_user_id"`
	Namespace          string                `json:"namespace"`
	Attempt            int                   `json:"attempt"`
	LeaseID            uuid.UUID             `json:"lease_id"`
	WorkerID           string                `json:"worker_id"`
	Status             string                `json:"status"`
	Operation          string                `json:"operation"`
	PreviousQuotaBytes *int64                `json:"previous_quota_bytes,omitempty"`
	UsedBytes          *int64                `json:"used_bytes,omitempty"`
	Claim              string                `json:"claim"`
	Volume             string                `json:"volume"`
	UID                *int                  `json:"uid,omitempty"`
	GID                *int                  `json:"gid,omitempty"`
	ProjectID          *int                  `json:"project_id,omitempty"`
	HardLimitBytes     *int64                `json:"hard_limit_bytes,omitempty"`
	Enforce            string                `json:"enforce,omitempty"`
	NamespaceReady     *bool                 `json:"namespace_ready,omitempty"`
	HomeReady          *bool                 `json:"home_ready,omitempty"`
	ExportVerified     *bool                 `json:"export_verified,omitempty"`
	ExportState        string                `json:"export_state,omitempty"`
	BackendKind        string                `json:"backend_kind,omitempty"`
	Longhorn           *model.LonghornReport `json:"longhorn,omitempty"`
	ErrorCode          string                `json:"error_code,omitempty"`
	ErrorMessage       string                `json:"error_message,omitempty"`
	Retryable          bool                  `json:"retryable,omitempty"`
}

func normalizedReceipt(r model.StorageTaskReport) ([]byte, error) {
	return json.Marshal(receipt{
		TaskID: r.TaskID, CoderUserID: r.CoderUserID, Namespace: r.Namespace,
		Attempt: r.Attempt, LeaseID: r.LeaseID, WorkerID: r.WorkerID, Status: r.Status,
		UsedBytes: r.UsedBytes,
		Claim:     r.Claim, Volume: r.Volume, UID: r.UID, GID: r.GID, ProjectID: r.ProjectID,
		HardLimitBytes: r.HardLimitBytes, Enforce: r.Enforce,
		NamespaceReady: r.NamespaceReady, HomeReady: r.HomeReady,
		ExportVerified: r.ExportVerified, ExportState: r.ExportState,
		BackendKind: r.BackendKind, Longhorn: r.Longhorn,
		ErrorCode: r.ErrorCode, ErrorMessage: r.ErrorMessage, Retryable: r.Retryable,
	})
}

// ClaimStorageTask leases one pending home task. Only tasks whose namespace is
// Ready are handed out, and every claim mints a new lease identity.
func (s *PG) ClaimStorageTask(ctx context.Context, workerID string, now time.Time) (*model.StorageTask, error) {
	return s.ClaimStorageTaskKind(ctx, workerID, "", now)
}

func (s *PG) ClaimStorageTaskKind(ctx context.Context, workerID, backendKind string, now time.Time) (*model.StorageTask, error) {
	workerID = strings.TrimSpace(workerID)
	if workerID == "" || len(workerID) > 128 {
		return nil, model.NewError(model.CodeValidationFailed, "worker_id is required").
			WithDetail("reason", "missing_worker_id")
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var t model.StorageTask
	err = tx.QueryRow(ctx, `
		SELECT t.task_id, t.coder_user_id, s.username, t.namespace, t.quota_bytes,
		       COALESCE(t.operation,'provision'), t.previous_quota_bytes, t.attempt
		FROM storage_tasks t
		JOIN subjects s USING (coder_user_id)
		JOIN homes h USING (coder_user_id)
		JOIN namespace_status ns USING (coder_user_id)
		WHERE (t.status='PENDING' OR (t.status='LEASED' AND t.lease_until < $1))
		  AND ns.ready = true
		  AND t.namespace = 'coder-u-' || t.coder_user_id::text
		  AND (($2 = '' AND h.backend_kind <> 'longhorn') OR ($2 <> '' AND h.backend_kind = $2))
		ORDER BY t.created_at
		LIMIT 1 FOR UPDATE OF t SKIP LOCKED`, now, backendKind).
		Scan(&t.TaskID, &t.CoderUserID, &t.Username, &t.Namespace, &t.QuotaBytes,
			&t.Operation, &t.PreviousQuotaBytes, &t.Attempt)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	t.Attempt++
	t.LeaseID = uuid.New()
	t.WorkerID = workerID
	lease := now.Add(5 * time.Minute)
	t.LeasedUntil = &lease
	if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET status='LEASED', attempt=$2,
		lease_until=$3, lease_id=$4, worker_id=$5, updated_at=$1 WHERE task_id=$6`,
		now, t.Attempt, lease, t.LeaseID, t.WorkerID, t.TaskID); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return &t, nil
}

// ReportStorageTask applies an idempotent executor report with full fencing.
func (s *PG) ReportStorageTask(ctx context.Context, taskID uuid.UUID, r model.StorageTaskReport, now time.Time) (*model.Home, error) {
	if r.Status != "READY" && r.Status != "FAILED" {
		return nil, model.NewError(model.CodeValidationFailed, "status must be READY or FAILED").
			WithDetail("reason", "invalid_status")
	}
	if r.Attempt < 1 {
		return nil, model.NewError(model.CodeValidationFailed, "attempt is required").
			WithDetail("reason", "missing_attempt")
	}
	if r.LeaseID == uuid.Nil {
		return nil, model.NewError(model.CodeValidationFailed, "lease_id is required").
			WithDetail("reason", "missing_lease")
	}
	if strings.TrimSpace(r.WorkerID) == "" {
		return nil, model.NewError(model.CodeValidationFailed, "worker_id is required").
			WithDetail("reason", "missing_worker")
	}
	if r.TaskID != uuid.Nil && r.TaskID != taskID {
		return nil, model.NewError(model.CodeValidationFailed, "task_id does not match the path").
			WithDetail("reason", "task_mismatch")
	}
	normalized, err := normalizedReceipt(r)
	if err != nil {
		return nil, err
	}

	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var (
		userID     uuid.UUID
		namespace  string
		status     string
		workerID   string
		quota      int64
		operation  string
		previous   *int64
		attempt    int
		leaseID    *uuid.UUID
		leaseUntil *time.Time
		stored     []byte
	)
	err = tx.QueryRow(ctx, `SELECT coder_user_id, namespace, status, worker_id, quota_bytes,
		COALESCE(operation,'provision'), previous_quota_bytes, attempt, lease_id, lease_until, receipt
		FROM storage_tasks WHERE task_id=$1 FOR UPDATE`, taskID).
		Scan(&userID, &namespace, &status, &workerID, &quota, &operation, &previous, &attempt, &leaseID, &leaseUntil, &stored)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if r.CoderUserID != uuid.Nil && r.CoderUserID != userID {
		return nil, model.NewError(model.CodeAccessDenied, "the report belongs to another account").
			WithDetail("reason", "owner_mismatch")
	}
	if namespace != model.NamespaceFor(userID) || r.Namespace != namespace {
		return nil, model.NewError(model.CodeAccessDenied, "the namespace does not match the task").
			WithDetail("reason", "namespace_mismatch")
	}
	home, err := loadHomeTx(ctx, tx, userID)
	if err != nil {
		return nil, err
	}
	if home.ProvisionTaskID == nil || *home.ProvisionTaskID != taskID {
		return nil, model.NewError(model.CodeConflict, "the task is not the current provision task").
			WithDetail("reason", "superseded_task")
	}

	// A terminal task accepts only a byte-identical normalized report. This is
	// checked before lease expiry so a retry of a lost receipt still succeeds,
	// while a different identity or volume for the same status conflicts.
	if status == "READY" || status == "FAILED" {
		var previous receipt
		decoded := len(stored) > 0 && json.Unmarshal(stored, &previous) == nil
		if decoded {
			canonical, err := json.Marshal(previous)
			if err == nil {
				decoded = bytes.Equal(canonical, normalized)
			} else {
				decoded = false
			}
		}
		if decoded && status == r.Status {
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return s.GetHome(ctx, userID)
		}
		return nil, model.NewError(model.CodeConflict,
			"the task already finished with a different result").
			WithDetail("reason", "conflicting_terminal_report")
	}

	// Fencing: same attempt, same lease, same worker, lease still live.
	if r.Attempt != attempt {
		return nil, model.NewError(model.CodeConflict, "the report comes from a stale attempt").
			WithDetail("reason", "stale_attempt").WithDetail("current_attempt", attempt)
	}
	if leaseID == nil || *leaseID != r.LeaseID {
		return nil, model.NewError(model.CodeConflict, "the report comes from a stale lease").
			WithDetail("reason", "stale_lease")
	}
	if workerID != r.WorkerID {
		return nil, model.NewError(model.CodeConflict, "the report comes from another worker").
			WithDetail("reason", "wrong_worker")
	}
	if leaseUntil == nil || !now.Before(*leaseUntil) {
		return nil, model.NewError(model.CodeConflict, "the lease has expired").
			WithDetail("reason", "lease_expired")
	}

	if r.UsedBytes != nil && *r.UsedBytes < 0 {
		return nil, model.NewError(model.CodeValidationFailed, "used_bytes must be non-negative").
			WithDetail("reason", "invalid_used_bytes")
	}
	if r.Status == "READY" {
		if operation == "resize" {
			if previous == nil || home.HardLimitBytes == nil || *home.HardLimitBytes != *previous {
				return nil, model.NewError(model.CodeConflict,
					"the previously confirmed hard limit changed; refusing this resize result").
					WithDetail("reason", "previous_quota_changed")
			}
		}
		if r.BackendKind == "longhorn" || home.BackendKind == "longhorn" {
			if err := validateLonghornReady(ctx, tx, userID, quota, r, home); err != nil {
				return nil, err
			}
		} else {
			if err := validateReady(ctx, tx, taskID, userID, quota, r, home); err != nil {
				return nil, err
			}
		}
		home.Status = model.HomeReady
		home.HardLimitBytes = r.HardLimitBytes
		home.Enforce = r.Enforce
		home.VolumeName = r.Volume
		home.UID, home.GID, home.ProjectID = r.UID, r.GID, r.ProjectID
		if r.BackendKind != "" {
			home.BackendKind = r.BackendKind
		}
		if r.Longhorn != nil {
			home.StorageClass, home.CSIDriver = r.Longhorn.StorageClass, r.Longhorn.CSIDriver
			home.Claim = r.Claim
		}
		if r.UsedBytes != nil {
			home.UsedBytes = r.UsedBytes
		}
		home.LastErrorCode, home.LastErrorMsg, home.LastErrorRetry = "", "", false
	} else {
		home.Status = model.HomeFailed
		if r.UsedBytes != nil {
			home.UsedBytes = r.UsedBytes
		}
		home.LastErrorCode, home.LastErrorMsg, home.LastErrorRetry = r.ErrorCode, r.ErrorMessage, r.Retryable
	}
	if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET status=$2, receipt=$3,
		error_code=$4, error_message=$5, used_bytes=$6, updated_at=$7 WHERE task_id=$1`,
		taskID, r.Status, string(normalized), r.ErrorCode, r.ErrorMessage, r.UsedBytes, now); err != nil {
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE homes SET status=$2, hard_limit_bytes=$3, used_bytes=$4,
		enforce=$5, volume_name=$6, uid=$7, gid=$8, project_id=$9, last_error_code=$10,
		last_error_msg=$11, last_error_retryable=$12, backend_kind=$14, namespace=$15, claim=$16,
		storage_class=$17, csi_driver=$18, updated_at=$13 WHERE coder_user_id=$1`,
		userID, home.Status, home.HardLimitBytes, home.UsedBytes, home.Enforce, home.VolumeName,
		home.UID, home.GID, home.ProjectID, home.LastErrorCode, home.LastErrorMsg,
		home.LastErrorRetry, now, home.BackendKind, home.Namespace, home.Claim, home.StorageClass,
		home.CSIDriver); err != nil {
		return nil, err
	}
	action := "home.provision.ready"
	if operation == "resize" {
		action = "home.resize.ready"
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: action, ActorID: uuid.Nil, SubjectID: &userID, ResourceType: "home",
		ResourceID: userID.String(), Decision: "info", Reason: r.Status,
		NewState: map[string]any{"status": home.Status, "hard_limit_bytes": home.HardLimitBytes,
			"operation": operation, "previous_quota_bytes": previous},
		OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHome(ctx, userID)
}

func validateReady(ctx context.Context, tx pgx.Tx, taskID, userID uuid.UUID, quota int64,
	r model.StorageTaskReport, home *model.Home) error {
	if r.Claim != model.HomeClaim(userID) {
		return model.NewError(model.CodeAccessDenied, "the claim does not belong to this account").
			WithDetail("reason", "claim_mismatch")
	}
	if r.Volume != "lab-home-"+strings.ReplaceAll(userID.String(), "-", "") {
		return model.NewError(model.CodeAccessDenied, "the volume does not belong to this account").
			WithDetail("reason", "volume_mismatch")
	}
	if r.UID == nil || r.GID == nil || r.ProjectID == nil {
		return model.NewError(model.CodeValidationFailed, "a READY report requires uid, gid and project_id").
			WithDetail("reason", "missing_identity")
	}
	if *r.UID < 10000 || *r.GID < 10000 || *r.UID == 65534 || *r.GID == 65534 || *r.ProjectID < 100000 {
		return model.NewError(model.CodeValidationFailed, "the POSIX/project identity is not a platform identity").
			WithDetail("reason", "unsupported_identity")
	}
	if r.HardLimitBytes == nil || *r.HardLimitBytes != quota || *r.HardLimitBytes%1048576 != 0 {
		return model.NewError(model.CodeConflict, "the reported capacity does not match the approved quota").
			WithDetail("reason", "quota_mismatch")
	}
	if !enforceValues[r.Enforce] {
		return model.NewError(model.CodeValidationFailed, "the enforcement mechanism is not supported").
			WithDetail("reason", "unsupported_enforcement")
	}
	if r.NamespaceReady == nil || !*r.NamespaceReady {
		return model.NewError(model.CodeConflict, "the namespace is not ready").
			WithDetail("reason", "namespace_not_ready")
	}
	if r.HomeReady == nil || !*r.HomeReady {
		return model.NewError(model.CodeValidationFailed, "home_ready evidence is required").
			WithDetail("reason", "missing_home_ready")
	}
	if r.ExportVerified == nil || !*r.ExportVerified || !exportStates[r.ExportState] {
		return model.NewError(model.CodeConflict, "the export is not verified").
			WithDetail("reason", "export_unverified")
	}
	// An existing identity is never reassigned through a new task.
	if home.VolumeName != "" && home.VolumeName != r.Volume {
		return model.NewError(model.CodeConflict, "the home already has another volume").
			WithDetail("reason", "volume_rebinding")
	}
	if home.UID != nil && *home.UID != *r.UID {
		return model.NewError(model.CodeConflict, "the home already has another UID").
			WithDetail("reason", "identity_rebinding")
	}
	if home.GID != nil && *home.GID != *r.GID {
		return model.NewError(model.CodeConflict, "the home already has another GID").WithDetail("reason", "identity_rebinding")
	}
	if home.ProjectID != nil && *home.ProjectID != *r.ProjectID {
		return model.NewError(model.CodeConflict, "the home already has another project ID").
			WithDetail("reason", "project_rebinding")
	}
	return nil
}

// RequestHomeProvision marks the home as provisioning and, in the same
// transaction, creates or reuses the real storage_tasks row. A retry of the
// same request returns the original task instead of minting a second identity.
func (s *PG) RequestHomeProvision(ctx context.Context, id, actor uuid.UUID, requested *int64, now time.Time) (*model.Home, error) {
	return s.RequestHomeProvisionKind(ctx, id, actor, requested, "", now)
}

func (s *PG) RequestHomeProvisionKind(ctx context.Context, id, actor uuid.UUID, requested *int64, backendKind string, now time.Time) (*model.Home, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	home, err := loadHomeTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	acct, err := loadAccountTx(ctx, tx, id)
	if err != nil {
		return nil, err
	}
	limit := acct.Limits.HomeBytes
	if requested != nil {
		limit = requested
	}
	if limit == nil || *limit <= 0 {
		return nil, model.NewError(model.CodeValidationFailed,
			"home_bytes is not configured for this user").
			WithDetail("reason", "quota_not_configured")
	}
	var idUID, idGID int
	var linuxName string
	if err := tx.QueryRow(ctx, `SELECT uid,gid,linux_username FROM home_identities WHERE owner_id=$1`, id).Scan(&idUID, &idGID, &linuxName); err == nil {
		if home.UID == nil {
			home.UID = &idUID
		}
		if home.GID == nil {
			home.GID = &idGID
		}
		if _, err := tx.Exec(ctx, `UPDATE homes SET uid=$2,gid=$3 WHERE coder_user_id=$1`, id, idUID, idGID); err != nil {
			return nil, err
		}
	}
	if backendKind != "" && home.BackendKind == "" {
		home.BackendKind = backendKind
		home.Namespace = model.NamespaceFor(id)
		home.Claim = model.HomeClaim(id)
		if backendKind == "longhorn" {
			home.StorageClass, home.CSIDriver = "lab-home-longhorn", "driver.longhorn.io"
		}
		if _, err := tx.Exec(ctx, `UPDATE homes SET backend_kind=$2, namespace=$3, claim=$4, storage_class=$5, csi_driver=$6 WHERE coder_user_id=$1`,
			id, home.BackendKind, home.Namespace, home.Claim, home.StorageClass, home.CSIDriver); err != nil {
			return nil, err
		}
	}
	if home.Status == model.HomeReady {
		if requested == nil || (home.HardLimitBytes != nil && *requested == *home.HardLimitBytes) {
			return home, tx.Commit(ctx)
		}
		if home.HardLimitBytes != nil && *requested < *home.HardLimitBytes {
			return nil, model.NewError(model.CodeConflict, "home shrink is not supported")
		}
		if *requested%1048576 != 0 {
			return nil, model.NewError(model.CodeValidationFailed, "requested_bytes must be MiB aligned")
		}
		var openID uuid.UUID
		var openStatus string
		var openQuota int64
		err := tx.QueryRow(ctx, `SELECT task_id,status,quota_bytes FROM storage_tasks WHERE coder_user_id=$1
			AND status IN ('PENDING','LEASED') FOR UPDATE`, id).Scan(&openID, &openStatus, &openQuota)
		if err == nil {
			if openStatus == "LEASED" {
				return nil, model.NewError(model.CodeConflict, "a home adjustment is already running")
			}
			if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET quota_bytes=$2,operation='resize',previous_quota_bytes=$3,updated_at=$4 WHERE task_id=$1`,
				openID, *requested, home.HardLimitBytes, now); err != nil {
				return nil, err
			}
			if _, err := tx.Exec(ctx, `UPDATE homes SET status='PROVISIONING',requested_bytes=$2,provision_task_id=$3,updated_at=$4 WHERE coder_user_id=$1`,
				id, *requested, openID, now); err != nil {
				return nil, err
			}
			if err := tx.Commit(ctx); err != nil {
				return nil, err
			}
			return s.GetHome(ctx, id)
		}
		task := uuid.New()
		if _, err := tx.Exec(ctx, `INSERT INTO storage_tasks (task_id,coder_user_id,namespace,quota_bytes,operation,previous_quota_bytes,status,created_at,updated_at)
			VALUES ($1,$2,$3,$4,'resize',$5,'PENDING',$6,$6)`, task, id, model.NamespaceFor(id), *requested, home.HardLimitBytes, now); err != nil {
			return nil, err
		}
		if _, err := tx.Exec(ctx, `UPDATE homes SET status='PROVISIONING',requested_bytes=$2,provision_task_id=$3,updated_at=$4 WHERE coder_user_id=$1`,
			id, *requested, task, now); err != nil {
			return nil, err
		}
		if err := tx.Commit(ctx); err != nil {
			return nil, err
		}
		return s.GetHome(ctx, id)
	}
	task := uuid.New()
	var openID uuid.UUID
	var openStatus string
	var openQuota int64
	var openOperation string
	err = tx.QueryRow(ctx, `SELECT task_id, status, quota_bytes, COALESCE(operation,'provision')
		FROM storage_tasks
		WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED') FOR UPDATE`, id).
		Scan(&openID, &openStatus, &openQuota, &openOperation)
	switch {
	case err == nil:
		task = openID
		if openStatus == "LEASED" && openQuota != *limit {
			return nil, model.NewError(model.CodeConflict,
				"a provisioning attempt is in progress; retry after it finishes").
				WithDetail("reason", "provisioning_in_progress")
		}
		if openStatus == "PENDING" && openQuota != *limit {
			if _, err := tx.Exec(ctx, `UPDATE storage_tasks SET quota_bytes=$2, updated_at=$3
				WHERE task_id=$1`, task, *limit, now); err != nil {
				return nil, err
			}
		}
	case errors.Is(err, pgx.ErrNoRows):
		// A terminal FAILED task is history; a retry always gets a new
		// generation that the executor can actually claim.
		if _, err := tx.Exec(ctx, `INSERT INTO storage_tasks
			(task_id, coder_user_id, namespace, quota_bytes, operation, status, created_at, updated_at)
			VALUES ($1,$2,$3,$4,'provision','PENDING',$5,$5)`,
			task, id, model.NamespaceFor(id), *limit, now); err != nil {
			return nil, err
		}
	default:
		return nil, err
	}
	if _, err := tx.Exec(ctx, `UPDATE homes SET status='PROVISIONING',
		provision_task_id=$2, requested_bytes=$4, last_error_code='', last_error_msg='', updated_at=$3
		WHERE coder_user_id=$1`, id, task, now, *limit); err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "home.provision.request", ActorID: actor, SubjectID: &id, ResourceType: "home",
		ResourceID: id.String(), Decision: "info",
		NewState:   map[string]any{"status": "PROVISIONING", "target_home_bytes": *limit, "task_id": task},
		OccurredAt: now,
	}); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	return s.GetHome(ctx, id)
}

func validateLonghornReady(ctx context.Context, tx pgx.Tx, userID uuid.UUID, quota int64,
	r model.StorageTaskReport, home *model.Home) error {
	if r.Claim != model.HomeClaim(userID) || r.Volume == "" {
		return model.NewError(model.CodeAccessDenied, "the Longhorn claim/volume does not belong to this account")
	}
	if r.Namespace != model.NamespaceFor(userID) || r.NamespaceReady == nil || !*r.NamespaceReady ||
		r.HomeReady == nil || !*r.HomeReady {
		return model.NewError(model.CodeConflict, "the Longhorn namespace or home is not ready")
	}
	if r.UID == nil || r.GID == nil || *r.UID < 10000 || *r.GID < 10000 {
		return model.NewError(model.CodeValidationFailed, "Longhorn READY requires a platform uid/gid")
	}
	if r.HardLimitBytes == nil || *r.HardLimitBytes != quota || *r.HardLimitBytes%1048576 != 0 {
		return model.NewError(model.CodeConflict, "the Longhorn capacity does not match the approved target")
	}
	if r.Enforce != "longhorn" {
		return model.NewError(model.CodeValidationFailed, "the Longhorn enforcement marker is not supported")
	}
	var initPVCUID string
	_ = tx.QueryRow(ctx, `SELECT init_pvc_uid FROM homes WHERE coder_user_id=$1`, userID).Scan(&initPVCUID)
	if initPVCUID != "" && r.Longhorn != nil && r.Longhorn.PVCUID != initPVCUID {
		return model.NewError(model.CodeConflict, "the Longhorn PVC instance does not match the initialized claim")
	}
	if r.Longhorn == nil || !r.Longhorn.Bound || r.Longhorn.AccessMode != "RWX" ||
		r.Longhorn.CapacityBytes != quota || r.Longhorn.PVCUID == "" || r.Longhorn.PVName == "" ||
		r.Longhorn.StorageClass != "lab-home-longhorn" || r.Longhorn.CSIDriver != "driver.longhorn.io" {
		return model.NewError(model.CodeConflict, "Longhorn binding evidence is incomplete or mismatched")
	}
	if home.VolumeName != "" && home.VolumeName != r.Volume {
		return model.NewError(model.CodeConflict, "the home already has another volume")
	}
	if home.UID != nil && *home.UID != *r.UID {
		return model.NewError(model.CodeConflict, "the home already has another UID")
	}
	if home.GID != nil && *home.GID != *r.GID {
		return model.NewError(model.CodeConflict, "the home already has another GID")
	}
	if home.Namespace != "" && home.Namespace != r.Namespace {
		return model.NewError(model.CodeConflict, "the home already has another namespace")
	}
	return nil
}
