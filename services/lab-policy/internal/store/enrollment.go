package store

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// StudentProfile defines the initial ceilings. No grant, GPU time, SSD, shared
// folder or managed backup membership is implied by enrollment.
type StudentProfile struct {
	Key        string `json:"key"`
	Cores      int    `json:"cores"`
	MemoryGiB  int    `json:"memory_gib"`
	HomeGiB    int    `json:"home_gib"`
	Workspaces int    `json:"workspaces"`
}

var studentProfiles = []StudentProfile{
	{Key: "starter", Cores: 2, MemoryGiB: 8, HomeGiB: 20, Workspaces: 1},
	{Key: "research", Cores: 4, MemoryGiB: 16, HomeGiB: 50, Workspaces: 2},
}

// StudentSetup is the administrator's view. Internal IDs, namespace errors
// and raw storage receipts stay out of the public response.
type StudentSetup struct {
	Stage   string           `json:"stage"`
	Reason  string           `json:"reason,omitempty"`
	Profile string           `json:"profile,omitempty"`
	Options []StudentProfile `json:"options,omitempty"`
}

func (s *PG) StudentSetup(ctx context.Context, id uuid.UUID) (*StudentSetup, error) {
	return readStudentSetup(ctx, s.pool, id)
}

type setupReader interface {
	QueryRow(context.Context, string, ...any) pgx.Row
}

// Use the same preflight query for the preview and the locked write. Only
// untouched basic accounts qualify. Existing disks and custom allocations
// are deliberately managed through their original paths.
func readStudentSetup(ctx context.Context, db setupReader, id uuid.UUID) (*StudentSetup, error) {
	b := engine.DefaultBudget(model.TierBasic)
	var profile, status string
	var active, basic, untouched, namespace, initialized bool
	err := db.QueryRow(ctx, `
		SELECT COALESCE(se.profile,''), h.status, s.status='active', s.tier='basic' AND NOT s.is_admin
		       AND NOT EXISTS (SELECT FROM platform_admins WHERE coder_user_id=$1),
		       h.status='NOT_CONFIGURED' AND h.backend_kind='' AND h.volume_name=''
		       AND h.hard_limit_bytes IS NULL AND h.requested_bytes IS NULL AND h.uid IS NULL AND h.gid IS NULL
		       AND h.provision_task_id IS NULL AND NOT h.initialized
		       AND (b.cpu_millicores,b.memory_bytes,b.gpu_standard,b.gpu_premium,b.max_workspaces,b.scratch_bytes,b.home_bytes)
		        IS NOT DISTINCT FROM ($2::bigint,$3::bigint,$4::int,$5::int,$6::int,$7::bigint,$8::bigint)
		       AND NOT EXISTS (SELECT FROM home_identities WHERE owner_id=$1)
		       AND NOT EXISTS (SELECT FROM ssd_identities WHERE owner_id=$1)
		       AND NOT EXISTS (SELECT FROM storage_tasks WHERE coder_user_id=$1)
		       AND NOT EXISTS (SELECT FROM workspace_bindings WHERE coder_user_id=$1)
		       AND NOT EXISTS (SELECT FROM exchange_bindings WHERE coder_user_id=$1)
		       AND NOT EXISTS (SELECT FROM grants WHERE subject_id=$1 AND revoked_at IS NULL)
		       AND NOT EXISTS (SELECT FROM reservations WHERE subject_id=$1)
		       AND NOT EXISTS (SELECT FROM training_jobs WHERE owner_id=$1),
		       COALESCE(ns.ready AND NOT ns.suspended,false), h.initialized
		FROM subjects s JOIN homes h USING (coder_user_id) JOIN budgets b USING (coder_user_id)
		LEFT JOIN namespace_status ns USING (coder_user_id)
		LEFT JOIN student_enrollments se ON se.owner_id=s.coder_user_id
		WHERE s.coder_user_id=$1`, id, b.CPUMillicores, b.MemoryBytes, b.GPUStandard, b.GPUPremium,
		b.MaxWorkspaces, b.ScratchBytes, b.HomeBytes).Scan(&profile, &status, &active, &basic, &untouched, &namespace, &initialized)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	view := &StudentSetup{Profile: profile, Stage: "blocked"}
	switch {
	case !active:
		view.Reason = "suspended"
	case profile != "":
		switch {
		case status == "FAILED":
			view.Stage = "failed"
		case !namespace:
			view.Stage = "namespace"
		case status == "READY" && initialized:
			view.Stage = "ready"
		default:
			view.Stage = "storage"
		}
	case !basic:
		view.Reason = "ineligible"
	case !untouched:
		view.Reason = "existing_setup"
	default:
		view.Stage = "available"
		view.Options = append([]StudentProfile(nil), studentProfiles...)
	}
	return view, nil
}

// EnrollStudent is the sole writer of student_enrollments. Everything except
// sequence consumption rolls back together, including the initial disk task.
func (s *PG) EnrollStudent(ctx context.Context, owner, actor uuid.UUID, username, key string, now time.Time) (*StudentSetup, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	view, err := enrollStudentTx(ctx, tx, owner, actor, username, key, now)
	if err != nil {
		return nil, err
	}
	return view, tx.Commit(ctx)
}

func enrollStudentTx(ctx context.Context, tx pgx.Tx, owner, actor uuid.UUID, username, key string, now time.Time) (*StudentSetup, error) {
	var profile StudentProfile
	for _, p := range studentProfiles {
		if p.Key == key {
			profile = p
			break
		}
	}
	if profile.Key == "" || username == "" {
		return nil, model.NewError(model.CodeValidationFailed, "username and a supported student profile are required")
	}
	if owner == actor {
		return nil, model.NewError(model.CodeAccessDenied, "self enrollment is not permitted")
	}
	var admin uuid.UUID
	err := tx.QueryRow(ctx, `SELECT coder_user_id FROM subjects JOIN platform_admins USING(coder_user_id)
		WHERE coder_user_id=$1 AND status='active' FOR SHARE`, actor).Scan(&admin)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, model.NewError(model.CodeAccessDenied, "active administrator required")
	}
	if err != nil {
		return nil, err
	}
	sub, err := scanSubject(tx.QueryRow(ctx, `SELECT `+subjectCols+` FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, owner))
	if err != nil {
		return nil, err
	}
	if sub.Username != username {
		return nil, model.NewError(model.CodeConflict, "account name has changed").WithDetail("reason", "account_changed")
	}
	acct, err := loadAccountTx(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	view, err := readStudentSetup(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	if view.Profile == key && view.Stage != "blocked" {
		return view, nil
	}
	if view.Stage != "available" || acct.Usage != (model.Counters{}) || acct.Reserved != (model.Counters{}) {
		return nil, model.NewError(model.CodeConflict, "account is not eligible for initial setup").WithDetail("reason", "setup_changed")
	}
	if err := allocateStudentIdentity(ctx, tx, owner, now); err != nil {
		return nil, err
	}
	home, err := loadHomeTx(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	if err := setHomeBackendTx(ctx, tx, home, "longhorn"); err != nil {
		return nil, err
	}
	target := int64(profile.HomeGiB) * engine.GiB
	_, err = tx.Exec(ctx, `UPDATE budgets SET cpu_millicores=$2, memory_bytes=$3, gpu_standard=0, gpu_premium=0,
		max_workspaces=$4, scratch_bytes=0, home_bytes=$5, updated_at=$6 WHERE coder_user_id=$1`,
		owner, profile.Cores*1000, int64(profile.MemoryGiB)*engine.GiB, profile.Workspaces, target, now)
	if err != nil {
		return nil, err
	}
	task, err := scheduleHomeTx(ctx, tx, home, &target, true, now)
	if err != nil {
		return nil, err
	}
	if task == nil {
		return nil, errors.New("initial home task was not scheduled")
	}
	if err := writeAccountTx(ctx, tx, owner, acct); err != nil {
		return nil, err
	}
	_, err = tx.Exec(ctx, `INSERT INTO student_enrollments(owner_id,actor_id,profile,initial_task_id,enrolled_at)
		VALUES ($1,$2,$3,$4,$5)`, owner, actor, key, *task, now)
	if err != nil {
		return nil, err
	}
	if err := appendAuditTx(ctx, tx, model.AuditEvent{
		Action: "home.provision.request", ActorID: actor, SubjectID: &owner, ResourceType: "home", ResourceID: owner.String(),
		Decision: "info", Reason: "student enrollment", OccurredAt: now,
		OldState: map[string]any{"budget": acct.Limits},
		NewState: map[string]any{"profile": profile, "task_id": *task, "target_home_bytes": target},
	}); err != nil {
		return nil, err
	}
	view, err = readStudentSetup(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	return view, nil
}

// A monotonically allocated uid is independent of names and login providers.
// Older manually allocated identities may overlap the new range. Skip them
// without ever adopting another person's UID, GID or Linux login.
func allocateStudentIdentity(ctx context.Context, tx pgx.Tx, owner uuid.UUID, now time.Time) error {
	for i := 0; i < 64; i++ {
		var uid int
		if err := tx.QueryRow(ctx, `SELECT nextval('student_home_uid')`).Scan(&uid); err != nil {
			return err
		}
		tag, err := tx.Exec(ctx, `INSERT INTO home_identities (owner_id,uid,gid,linux_username,created_at,updated_at)
			SELECT $1::uuid,$2::int,$2::int,$3::text,$4::timestamptz,$4::timestamptz
			WHERE NOT EXISTS (SELECT FROM homes WHERE uid=$2 OR gid=$2)
			  AND NOT EXISTS (SELECT FROM home_identities WHERE gid=$2)
			  AND NOT EXISTS (SELECT FROM ssd_identities WHERE uid=$2 OR gid=$2)
			  AND NOT EXISTS (SELECT FROM exchange_bindings WHERE posix_uid=$2)
			ON CONFLICT DO NOTHING`, owner, uid, fmt.Sprintf("lab%d", uid), now)
		if err != nil {
			return err
		}
		if tag.RowsAffected() == 1 {
			return nil
		}
	}
	return model.NewError(model.CodeConflict, "unable to allocate a unique home identity")
}
