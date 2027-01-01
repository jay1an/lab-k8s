package store

import (
	"context"
	"errors"
	"reflect"
	"slices"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

const trainingFields = `id,owner_id,spec,status,reason,phase,outcome,posix_uid,volume_name,grant_id,extra_gpu_cards,
 contract,public_claims,job_uid,pod_uid,deadline,phase_seconds,created_at,updated_at,ready_at,started_at,finished_at,exit_code,exchange_ref,placement,retained_pin,pair_state,resume_checkpoint,snapshot_version`
const trainingColumns = trainingFields + `,log_tail`

// Only the public list and detail need this lookup. The partial unique
// index permits at most one live task per owner, even across history pages.
// The uncorrelated subquery reads its source once per SQL statement.
const sourceInUse = `COALESCE(id::text = (SELECT spec->'resume'->>'job_id'
 FROM training_jobs WHERE owner_id=$1 AND finished_at IS NULL),false)`

func scanOwnerTraining(row pgx.Row, extra ...any) (*model.TrainingPlan, error) {
	var inUse bool
	p, err := scanTraining(row, append([]any{&inUse}, extra...)...)
	if err == nil && inUse {
		p.FileState = "in_use"
	}
	return p, err
}

func scanTraining(row pgx.Row, extra ...any) (*model.TrainingPlan, error) {
	var p model.TrainingPlan
	fields := []any{&p.ID, &p.Owner, &p.Spec, &p.Status, &p.Reason, &p.Phase, &p.Outcome, &p.UID, &p.Volume, &p.GrantID, &p.Extra,
		&p.Contract, &p.Claims, &p.JobUID, &p.PodUID, &p.Deadline, &p.PhaseSeconds, &p.CreatedAt, &p.UpdatedAt, &p.ReadyAt, &p.StartedAt, &p.FinishedAt, &p.ExitCode, &p.Exchange, &p.Placement, &p.RetainedPin, &p.Pair, &p.Checkpoint, &p.SnapshotVersion, &p.LogTail}
	err := row.Scan(append(fields, extra...)...)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	p.Output = "LabRuns/" + p.ID.String()
	return &p, nil
}

func trainingAudit(ctx context.Context, tx pgx.Tx, p *model.TrainingPlan, now time.Time) error {
	return appendAuditTx(ctx, tx, model.AuditEvent{Action: "training." + p.Status, ActorID: p.Owner, SubjectID: &p.Owner,
		ResourceType: "training", ResourceID: p.ID.String(), Decision: "info", Reason: p.Reason,
		NewState: map[string]any{"phase": p.Phase, "status": p.Status, "outcome": p.Outcome, "exit_code": p.ExitCode,
			"gpu_count": p.Spec.Cards(), "node_count": p.Spec.Hosts(), "gpu_type_id": p.Charge().GPUTypeID, "launcher": p.Spec.Launcher}, OccurredAt: now})
}

func saveTraining(ctx context.Context, tx pgx.Tx, old, p *model.TrainingPlan, now time.Time) error {
	if reflect.DeepEqual(old, p) {
		return nil
	}
	p.UpdatedAt = now
	_, err := tx.Exec(ctx, `UPDATE training_jobs SET status=$2,reason=$3,phase=$4,outcome=$5,grant_id=$6,extra_gpu_cards=$7,
  contract=$8,public_claims=$9,job_uid=$10,pod_uid=$11,deadline=$12,phase_seconds=$13,updated_at=$14,
  ready_at=$15,started_at=$16,finished_at=$17,exit_code=$18,log_tail=$19,placement=$20,pair_state=$21,resume_checkpoint=$22 WHERE id=$1`,
		p.ID, p.Status, p.Reason, p.Phase, p.Outcome, p.GrantID, p.Extra, p.Contract, p.Claims, p.JobUID, p.PodUID, p.Deadline, p.PhaseSeconds,
		now, p.ReadyAt, p.StartedAt, p.FinishedAt, p.ExitCode, p.LogTail, p.Placement, p.Pair, p.Checkpoint)
	if err != nil {
		return err
	}
	trainingCredits(ctx, tx, old, p, now)
	if old.Status != p.Status || old.Outcome != p.Outcome {
		return trainingAudit(ctx, tx, p, now)
	}
	return nil
}

// File actions describe what CPU preparation did, not whether the owner
// still has those files. No path inspection, volume mount or deletion is
// performed here. Never suggest cleanup while a related writer is active.
func trainingFileState(p *model.TrainingPlan) string {
	if p.FinishedAt == nil || p.Phase != "" {
		return ""
	}
	if p.FileState == "in_use" {
		return "in_use"
	}
	if p.StartedAt != nil || p.Status == "succeeded" || p.Reason == "script_error" || (p.Reason == "oom" && p.ReadyAt != nil) {
		return ""
	}
	// The installer runs after copying the project. ReadyAt survives a
	// cancellation or timeout in the queue, even after the Pod is retired.
	if p.ReadyAt != nil || p.Reason == "dependency_failed" {
		return "prepared"
	}
	if p.JobUID != nil {
		switch p.Reason {
		case "user_cancelled", "access_changed", "deadline", "oom", "prepare_error",
			"storage_full", "storage_error", "output_exists", "project_changed", "project_too_large":
			return "possible"
		}
	}
	return ""
}

// Releasing the CPU preparation Pod is part of preparation. Only show
// "stopping" when no subsequent phase will start. Keep the training time
// limit and exit code independent of the preparation container.
func publicTraining(p *model.TrainingPlan) *model.TrainingJob {
	result := p.TrainingJob
	result.FileState = trainingFileState(p)
	result.CanResume = resumeCandidate(p)
	if p.Status == "queued" {
		result.QueuedAt = p.ReadyAt
		expires := queueDeadline(p.CreatedAt)
		result.QueueExpiresAt = &expires
	}
	if p.Phase == "prepare" {
		result.Deadline = nil
		if p.Outcome == "queued" {
			result.Status = "preparing"
			result.ExitCode = nil
		}
	}
	return &result
}

func (s *PG) TrainingHistory(ctx context.Context, owner uuid.UUID) ([]model.TrainingJob, error) {
	jobs, _, err := s.TrainingHistoryPage(ctx, owner, 0, "")
	return jobs, err
}

// TrainingHistoryPage preserves the original (newest first, UUID ascending)
// order. The cursor is only a position, never an identity or permission.
func (s *PG) TrainingHistoryPage(ctx context.Context, owner uuid.UUID, limit int, cursor string) ([]model.TrainingJob, string, error) {
	if limit <= 0 || limit > 40 {
		limit = 40
	}
	query := `SELECT ` + trainingFields + `,''::text,` + sourceInUse + ` FROM training_jobs WHERE owner_id=$1`
	args := []any{owner, limit + 1}
	if cursor != "" {
		t, id, err := decodeCursor(cursor)
		if err != nil || id == uuid.Nil || encodeCursor(t, id) != cursor {
			return nil, "", model.NewError(model.CodeValidationFailed, "invalid cursor")
		}
		query += ` AND (created_at < $3 OR (created_at = $3 AND id > $4))`
		args = append(args, t, id)
	}
	rows, err := s.pool.Query(ctx, query+` ORDER BY created_at DESC,id LIMIT $2`, args...)
	if err != nil {
		return nil, "", err
	}
	defer rows.Close()
	jobs := []model.TrainingJob{}
	for rows.Next() {
		p, err := scanOwnerTraining(rows)
		if err != nil {
			return nil, "", err
		}
		jobs = append(jobs, *publicTraining(p))
	}
	if err := rows.Err(); err != nil {
		return nil, "", err
	}
	if len(jobs) > limit {
		last := jobs[limit-1]
		return jobs[:limit], encodeCursor(last.CreatedAt, last.ID), nil
	}
	return jobs, "", nil
}

func (s *PG) TrainingByID(ctx context.Context, owner, id uuid.UUID, now time.Time) (*model.TrainingJob, error) {
	// A selected one-time approval may expire before the queue limit. The
	// owner might acquire a regular entitlement meanwhile, so keep both dates.
	const approval = `CASE WHEN status='queued' AND spec ? 'training_grant_id' THEN
	 (SELECT valid_until FROM grants WHERE subject_id=$1 AND gpu_scope='training'
	    AND id=(training_jobs.spec->>'training_grant_id')::uuid AND revoked_at IS NULL AND dispatched_at IS NULL)
	 END`
	var validUntil *time.Time
	row := s.pool.QueryRow(ctx, `SELECT `+trainingColumns+`,`+sourceInUse+`,`+approval+`
	 FROM training_jobs WHERE owner_id=$1 AND id=$2`, owner, id)
	p, err := scanOwnerTraining(row, &validUntil)
	if err != nil {
		return nil, err
	}
	job := publicTraining(p)
	if job.Status == "queued" {
		job.ApprovalExpiresAt = validUntil
		job.QueueShortfall, err = s.queueShortfall(ctx, job, now)
		if err != nil {
			return nil, err
		}
	}
	if pair, placement := p.Pair, p.Placement; pair != nil && placement != nil && placement.Peer != nil {
		job.NodeLogs = []model.TrainingNodeLog{
			{Node: placement.Node, LogTail: pair.Members[0].LogTail},
			{Node: placement.Peer.Node, LogTail: pair.Members[1].LogTail},
		}
	}
	return job, nil
}

type trainingEnv struct {
	allowance *model.TrainingAllowance
	subject   model.Subject
	home      *model.Home
	account   *engine.Account
	grants    []model.Grant
	pools     map[model.PoolID]model.Pool
	live      map[uuid.UUID]int
	ready     bool
}

// Serialize grants, usage and reservations with the Coder admission transaction.
// Hold the owner before the task row. Never infer the claim from a username.
func trainingOwner(ctx context.Context, tx pgx.Tx, owner uuid.UUID) (*trainingEnv, error) {
	var env trainingEnv
	subj, err := lockSubjectTx(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	env.subject = *subj
	if env.account, err = loadAccountTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	if env.home, err = readHome(ctx, tx, owner); err != nil {
		return nil, err
	}
	if env.grants, err = loadGrantsTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	if env.pools, err = loadPoolsTx(ctx, tx); err != nil {
		return nil, err
	}
	if env.live, err = loadGrantLiveTx(ctx, tx, owner); err != nil {
		return nil, err
	}
	var mode string
	err = tx.QueryRow(ctx, `SELECT COALESCE((SELECT mode FROM account_training_permissions WHERE owner_id=$1),''), initialized AND NOT EXISTS(SELECT 1 FROM home_migrations WHERE owner_id=$1 AND state='COPYING')
  AND NOT EXISTS(SELECT 1 FROM exchange_bindings WHERE coder_user_id=$1 AND NOT identity_active)
  FROM homes WHERE coder_user_id=$1`, owner).Scan(&mode, &env.ready)
	if env.allowance = model.JobAllowance(mode); env.allowance != nil {
		env.account.Limits.GPUStandard = &env.allowance.StandardCards
	}
	return &env, err
}

func (e *trainingEnv) allowed() *model.Error {
	h := e.home
	if e.subject.Status != model.AccountActive {
		return model.NewError(model.CodeAccessDenied, "inactive owner")
	}
	if !e.ready || h.Status != model.HomeReady || h.HardLimitBytes == nil || *h.HardLimitBytes <= 0 || h.UID == nil || h.GID == nil ||
		*h.UID < 1000 || *h.UID != *h.GID || h.VolumeName == "" || h.BackendKind != "longhorn" || h.StorageClass != "lab-home-longhorn" ||
		h.CSIDriver != "driver.longhorn.io" || h.Namespace != model.NamespaceFor(e.subject.CoderUserID) || h.Claim != model.HomeClaim(e.subject.CoderUserID) {
		return model.NewError(model.CodeHomeNotReady, "training requires a ready personal volume")
	}
	return nil
}

func (e *trainingEnv) evaluate(spec model.Spec, now time.Time, idle bool) engine.Decision {
	pool, _ := model.PoolFor(spec)
	acct := e.account
	live := e.live
	if idle {
		acct = &engine.Account{Limits: e.account.Limits}
		live = nil
	}
	grants := make([]model.Grant, 0, len(e.grants))
	for _, g := range e.grants {
		if g.WorkspaceID != nil || g.Pool != pool {
			continue
		}
		// Select a single grant that can cover the full shortfall. A tier
		// grant cannot increase the base ceiling or hide a usable extra grant.
		if g.GPUScope == "tier" && acct.CheckReserve(spec, false) != nil {
			continue
		}
		if g.GPUScope == "tier_extra" && acct.WithGPUHeadroom(g.MaxSpec).CheckReserve(spec, false) != nil {
			continue
		}
		grants = append(grants, g)
	}
	return engine.Evaluate(engine.AdmissionInput{Subject: e.subject, Home: *e.home, Account: acct,
		Pools: e.pools, Grants: grants, TemplatePool: pool, TemplateOK: true, Spec: spec,
		AddsWorkspace: false, GrantLive: live, Now: now})
}

func (s *PG) SubmitTraining(ctx context.Context, owner, key uuid.UUID, spec model.TrainingSpec, now time.Time) (*model.TrainingJob, error) {
	return s.submitTraining(ctx, owner, key, spec, now, false)
}

// Dynamic access is checked again after taking the same subject lock used
// for changing a GPU quota or retiring an account.
func (s *PG) SubmitStudentTraining(ctx context.Context, owner, key uuid.UUID, spec model.TrainingSpec, now time.Time) (*model.TrainingJob, error) {
	return s.submitTraining(ctx, owner, key, spec, now, true)
}

func (s *PG) StudentTraining(ctx context.Context, owner uuid.UUID) (bool, error) {
	return studentTraining(ctx, s.pool, owner)
}

func studentTraining(ctx context.Context, db rowReader, owner uuid.UUID) (bool, error) {
	var ok bool
	err := db.QueryRow(ctx, `SELECT EXISTS(SELECT FROM account_training_permissions WHERE owner_id=$1)`, owner).Scan(&ok)
	return ok, err
}

func (s *PG) submitTraining(ctx context.Context, owner, key uuid.UUID, spec model.TrainingSpec, now time.Time, dynamic bool) (*model.TrainingJob, error) {
	if key == uuid.Nil || owner == uuid.Nil {
		return nil, model.NewError(model.CodeValidationFailed, "request key required")
	}
	if err := spec.Validate(); err != nil {
		return nil, err
	}
	if spec.HardwareRequested() && spec.GPUCount == nil {
		one := 1
		spec.GPUCount = &one
	}
	if spec.Args == nil {
		spec.Args = []string{}
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	env, err := trainingOwner(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	if dynamic {
		enabled, err := studentTraining(ctx, tx, owner)
		if err != nil {
			return nil, err
		}
		if !enabled {
			return nil, ErrNotFound
		}
	}
	if closing, err := studentClosing(ctx, tx, owner); err != nil {
		return nil, err
	} else if closing {
		return nil, studentConflict("student_changed")
	}
	if e := env.allowed(); e != nil {
		return nil, e
	}
	existing, err := scanTraining(tx.QueryRow(ctx, `SELECT `+trainingColumns+` FROM training_jobs WHERE owner_id=$1 AND request_key=$2`, owner, key))
	if err == nil {
		saved := existing.Spec
		// A pre-upgrade request with an omitted count still denotes one card.
		if saved.Cards() == 1 && spec.Cards() == 1 {
			saved.GPUCount = nil
			spec.GPUCount = nil
		}
		if !reflect.DeepEqual(spec, saved) {
			return nil, model.NewError(model.CodeConflict, "training request changed")
		}
		return publicTraining(existing), nil
	}
	if !errors.Is(err, ErrNotFound) {
		return nil, err
	}
	// Validate even if all current resources are in use. Actual dispatch always
	// re-evaluates against the live ledger and available capacity.
	if d := env.evaluate(spec.Resources("prepare"), now, true); !d.Allow {
		return nil, d.Err
	}
	if _, denied := env.eligible(spec, now); denied != nil {
		return nil, denied
	}
	var ref *model.TrainingExchangeRef
	if spec.UsesExchange() {
		ref, err = trainingExchange(ctx, tx, owner, *env.home.UID)
		if err != nil {
			return nil, err
		}
		if ref == nil {
			return nil, model.NewError(model.CodeAccessDenied, "experiment files unavailable").WithDetail("reason", "training_exchange_unavailable")
		}
	}
	contract, err := resumeContract(ctx, tx, env, owner, spec, ref)
	if err != nil {
		return nil, err
	}
	p, err := scanTraining(tx.QueryRow(ctx, `INSERT INTO training_jobs(id,owner_id,request_key,spec,posix_uid,volume_name,status,created_at,updated_at,exchange_ref,contract,snapshot_version,retained_pin)
   VALUES($1,$2,$3,$4,$5,$6,'submitted',$7,$7,$8,$9,1,
       COALESCE((SELECT retained_pin FROM training_bindings WHERE owner_id=$2 AND volume_name=$6),'')) RETURNING `+trainingColumns, uuid.New(), owner, key, spec, *env.home.UID, env.home.VolumeName, now, ref, contract))
	if isUniqueViolation(err) {
		return nil, model.NewError(model.CodeConflict, "wait for the active training job to finish").WithDetail("reason", "training_active")
	}
	if err != nil {
		return nil, err
	}
	if err := trainingAudit(ctx, tx, p, now); err != nil {
		return nil, err
	}
	return publicTraining(p), tx.Commit(ctx)
}

func stopTraining(p *model.TrainingPlan, result, reason string, now time.Time) {
	if p.FinishedAt != nil {
		return
	}
	p.Reason = reason
	if p.Phase == "" {
		p.Status = result
		p.FinishedAt = &now
		return
	}
	p.Status = "stopping"
	p.Outcome = result
}

func (s *PG) CancelTraining(ctx context.Context, owner, id uuid.UUID, now time.Time) (*model.TrainingJob, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	p, err := scanTraining(tx.QueryRow(ctx, `SELECT `+trainingColumns+` FROM training_jobs WHERE id=$1 AND owner_id=$2 FOR UPDATE`, id, owner))
	if err != nil {
		return nil, err
	}
	old := *p
	if p.Status != "stopping" || p.Outcome == "queued" {
		stopTraining(p, "cancelled", "user_cancelled", now)
	}
	if err := saveTraining(ctx, tx, &old, p, now); err != nil {
		return nil, err
	}
	return publicTraining(p), tx.Commit(ctx)
}

type TrainingScope struct {
	ManagedStudents bool
	ExchangeEnabled bool
	Owners          map[uuid.UUID]bool
	Claims          map[uuid.UUID][]string
}

func (s TrainingScope) claims(id uuid.UUID, spec model.TrainingSpec) []string {
	claims := []string{}
	if spec.ProjectSource == model.TrainingExample {
		return claims
	}
	for _, name := range []string{"datasets", "models"} {
		if slices.Contains(s.Claims[id], name) {
			claims = append(claims, name)
		}
	}
	return claims
}

// Recheck the approved public volume on submission and on every poll.
// A folder name or a successful Cloud selection never conveys access.
func (s TrainingScope) InputAllowed(id uuid.UUID, spec model.TrainingSpec) bool {
	return !spec.PublicInput() || slices.Contains(s.Claims[id], spec.InputSource)
}
