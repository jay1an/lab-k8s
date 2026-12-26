package store

import (
	"context"
	"errors"
	"regexp"
	"slices"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// A student's requested services are distinct from receipts from other
// systems. Advisor keys identify the directory subject, never a reusable name.
type StudentOptions struct {
	GPUs     int      `json:"gpus"`
	Training string   `json:"training,omitempty"`
	Exchange bool     `json:"exchange"`
	Projects bool     `json:"projects"`
	Advisors []string `json:"advisors,omitempty"`
}

func (o StudentOptions) Equal(other StudentOptions) bool {
	return o.GPUs == other.GPUs && o.Training == other.Training && o.Exchange == other.Exchange && o.Projects == other.Projects && slices.Equal(o.Advisors, other.Advisors)
}

// An omitted mode keeps R79 semantics. Training-only access never changes a
// workspace budget. Managed students with shared GPUs use the same base in both.
func (o StudentOptions) HasTraining() bool {
	choice, valid := model.StudentChoice(o.GPUs, o.Training)
	return valid && choice.CanTrain()
}
func (o StudentOptions) NeedsDisk() bool { return o.HasTraining() || o.Exchange || o.Projects }

func (o StudentOptions) reducesGPU(previous StudentOptions) bool {
	next, valid := model.StudentChoice(o.GPUs, o.Training)
	before, known := model.StudentChoice(previous.GPUs, previous.Training)
	return !valid || !known || next.Reduces(before)
}

func (o StudentOptions) Empty() bool { return o.Equal(StudentOptions{}) }

var ErrStudentOptions = errors.New("invalid student options")

var advisorKey = regexp.MustCompile("^[a-f0-9]{64}$")

func (opt StudentOptions) Validate() error {
	if _, valid := model.StudentChoice(opt.GPUs, opt.Training); !valid || len(opt.Advisors) > model.MaxStudentAdvisors() {
		return ErrStudentOptions
	}
	for i, key := range opt.Advisors {
		if !advisorKey.MatchString(key) || slices.Contains(opt.Advisors[:i], key) {
			return ErrStudentOptions
		}
	}
	return nil
}

type ServiceReceipt struct {
	Exchange bool     `json:"exchange"`
	Projects bool     `json:"projects"`
	Training bool     `json:"training"`
	Advisors []string `json:"advisors,omitempty"`
}

// StudentServices deliberately contains no IdP, NAS, PVC or Cloud identifiers.
type StudentServices struct {
	ID          uuid.UUID       `json:"id"`
	Owner       *uuid.UUID      `json:"coder_user_id,omitempty"`
	Username    string          `json:"username"`
	Revision    int64           `json:"revision"`
	Settings    StudentOptions  `json:"settings"`
	Observed    ServiceReceipt  `json:"observed"`
	Stage       string          `json:"stage"`
	Issue       string          `json:"issue,omitempty"`
	Retirement  string          `json:"retirement,omitempty"`
	Completed   *time.Time      `json:"completed_at,omitempty"`
	Activity    StudentActivity `json:"activity"`
	Busy        bool            `json:"busy"`
	StorageBusy bool            `json:"storage_busy"`
	Compute     bool            `json:"compute"`
}

// Training can be queued with zero resource usage. GPU charges can also
// outlive a job while its release is reconciled. Report the same evidence
// that blocks an account change, without exposing job or workspace names.
type StudentActivity struct {
	Workspace bool   `json:"workspace"`
	Training  string `json:"training,omitempty"`
	GPUHeld   bool   `json:"gpu_held"`
}

func (a StudentActivity) busy() bool { return a.Workspace || a.Training != "" || a.GPUHeld }

// training_one_active_owner guarantees a single unfinished status per student.
const studentActivity = `(EXISTS(SELECT FROM ledger WHERE coder_user_id=p.owner_id
        AND used_workspaces+reserved_workspaces>0)
    OR EXISTS(SELECT FROM reservations WHERE subject_id=p.owner_id AND state IN ('RESERVED','COMMITTED'))),
    COALESCE((SELECT status FROM training_jobs WHERE owner_id=p.owner_id AND finished_at IS NULL),''),
    EXISTS(SELECT FROM ledger WHERE coder_user_id=p.owner_id AND
        used_gpu_standard+reserved_gpu_standard+used_gpu_premium+reserved_gpu_premium>0)`

const serviceColumns = `p.id,p.owner_id,p.username,p.revision,p.settings,p.observed,p.stage,p.issue,p.retirement,p.completed_at,` + studentActivity + `,
    EXISTS(SELECT FROM storage_tasks WHERE coder_user_id=p.owner_id AND status IN ('PENDING','LEASED')),
    (EXISTS(SELECT FROM homes WHERE coder_user_id=p.owner_id AND status<>'NOT_CONFIGURED')
    OR (p.owner_id IS NULL AND EXISTS(SELECT FROM member_registrations WHERE request_id=p.id AND profile<>'none')))`
const studentPredicate = `EXISTS (SELECT FROM member_registrations r WHERE r.request_id=p.id
    AND r.idp_id=p.idp_id AND r.username=p.username AND r.activated_at IS NOT NULL AND r.academic_role='student'
    AND r.coder_user_id IS NOT DISTINCT FROM p.owner_id)
    AND (p.owner_id IS NULL OR EXISTS(SELECT FROM subjects s WHERE s.coder_user_id=p.owner_id
    AND s.username=p.username AND NOT s.is_admin AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=p.owner_id)))`

func scanServices(row pgx.Row) (StudentServices, error) {
	var m StudentServices
	err := row.Scan(&m.ID, &m.Owner, &m.Username, &m.Revision, &m.Settings, &m.Observed, &m.Stage, &m.Issue, &m.Retirement,
		&m.Completed, &m.Activity.Workspace, &m.Activity.Training, &m.Activity.GPUHeld, &m.StorageBusy, &m.Compute)
	m.Busy = m.Activity.busy()
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return m, err
}

// studentControl owns all changes to a managed student's permanent GPU
// settings. Never infer this relationship from a tier or academic role:
// some pre-registration students still have manually managed budgets.
type studentControl struct {
	managed, retiring bool
}

func readStudentControl(ctx context.Context, db rowReader, owner uuid.UUID) (studentControl, error) {
	var retiring bool
	err := db.QueryRow(ctx, `SELECT retirement<>'' FROM student_services WHERE owner_id=$1`, owner).Scan(&retiring)
	if errors.Is(err, pgx.ErrNoRows) {
		return studentControl{}, nil
	}
	if err != nil {
		return studentControl{}, err
	}
	return studentControl{managed: true, retiring: retiring}, nil
}

// HasManagedGPUAccess is the administrator's preview only. Every mutation
// reads the same rule after acquiring the subject lock.
func (s *PG) HasManagedGPUAccess(ctx context.Context, owner uuid.UUID) (bool, error) {
	control, err := readStudentControl(ctx, s.pool, owner)
	return control.managed, err
}

func (s *PG) Services(ctx context.Context) ([]StudentServices, error) {
	return services(ctx, s.pool)
}

// A first sign-in can link a registration between two reads. Read both
// halves from the same snapshot so the portal never sees mixed identities.
func (s *PG) MemberRoster(ctx context.Context) ([]Registration, []StudentServices, error) {
	tx, err := s.pool.BeginTx(ctx, pgx.TxOptions{IsoLevel: pgx.RepeatableRead, AccessMode: pgx.ReadOnly})
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback(ctx)
	rows, err := registrations(ctx, tx)
	if err != nil {
		return nil, nil, err
	}
	plans, err := services(ctx, tx)
	if err != nil {
		return nil, nil, err
	}
	return rows, plans, tx.Commit(ctx)
}

func services(ctx context.Context, db rosterReader) ([]StudentServices, error) {
	rows, err := db.Query(ctx, `SELECT `+serviceColumns+` FROM student_services p WHERE `+studentPredicate+` ORDER BY p.username`)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(rows, func(r pgx.CollectableRow) (StudentServices, error) { return scanServices(r) })
}

func initialStage(o StudentOptions, linked bool) string {
	if o.NeedsDisk() && !linked && len(o.Advisors) == 0 {
		return "portal"
	}
	if o.Empty() {
		return "ready"
	}
	return "queued"
}

func registerServices(ctx context.Context, tx pgx.Tx, m Registration) error {
	if m.Role == "teacher" {
		return nil
	}
	_, err := tx.Exec(ctx, `INSERT INTO student_services(id,actor_id,username,idp_id,settings,stage)
        VALUES($1,$2,$3,$4,$5,$6)`, m.RequestID, m.Actor, m.Username, m.IDP, m.Access, initialStage(m.Access, false))
	return err
}

func linkServices(ctx context.Context, tx pgx.Tx, m Registration, owner uuid.UUID, setup string) error {
	var options StudentOptions
	err := tx.QueryRow(ctx, `UPDATE student_services SET owner_id=$2,revision=revision+1,
       stage='queued',issue='',next_check=now(),updated_at=now(),lease=NULL,leased_until=NULL
       WHERE id=$1 AND owner_id IS NULL AND retirement='' AND idp_id=$3 RETURNING settings`, m.RequestID, owner, m.IDP).Scan(&options)
	if errors.Is(err, pgx.ErrNoRows) {
		// A pre-upgrade registration can still sign in. A retirement or a
		// mismatched R79 plan must never be treated as an older registration.
		var prior bool
		if err = tx.QueryRow(ctx, `SELECT NOT EXISTS(SELECT FROM student_services WHERE id=$1)
            AND EXISTS(SELECT FROM member_registrations WHERE request_id=$1 AND initial_access='{}'::jsonb)`, m.RequestID).Scan(&prior); err != nil {
			return err
		}
		if prior {
			return nil
		}
		return ErrConflict
	}
	if err != nil {
		return err
	}
	if options.GPUs > 0 && (setup == "starter" || setup == "research") {
		if err = applyGPU(ctx, tx, owner, options.GPUs); err != nil {
			return err
		}
	}
	if options.Empty() {
		_, err = tx.Exec(ctx, `UPDATE student_services SET stage='ready' WHERE id=$1`, m.RequestID)
	}
	return err
}

// Called with the subject locked by workspace/training admission. Do not
// admit new work between the final idle check and the actual withdrawal.
func studentClosing(ctx context.Context, tx pgx.Tx, id uuid.UUID) (bool, error) {
	var closing bool
	err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM student_services p WHERE p.owner_id=$1 AND
        (retirement<>'' OR (settings->'exchange'='false'::jsonb AND
        EXISTS(SELECT FROM exchange_bindings WHERE coder_user_id=p.owner_id AND enabled))))`, id).Scan(&closing)
	return closing, err
}

// StudentCloudAccess exposes only observed, currently desired Cloud links.
func (s *PG) StudentCloudAccess(ctx context.Context, id uuid.UUID) (exchange, projects bool, err error) {
	err = s.pool.QueryRow(ctx, `SELECT active AND mounted,active AND projects AND
        (CASE WHEN wants_exchange THEN mounted ELSE personal END)
        FROM (SELECT p.retirement='' AND s.status='active' AND h.status='READY' AND h.initialized AS active,
        p.settings->'exchange'='true'::jsonb AS wants_exchange,
        (p.settings->'exchange'='true'::jsonb AND p.observed->>'exchange' IS NOT DISTINCT FROM 'true'
            AND e.enabled IS TRUE AND e.phase='ready') AS mounted,
        (p.settings->'projects'='true'::jsonb AND p.observed->>'projects' IS NOT DISTINCT FROM 'true') AS projects,
        v.view_id IS NOT NULL AND v.volume_name=h.volume_name AND v.posix_uid=h.uid AND e.enabled IS NOT TRUE AS personal
        FROM student_services p JOIN subjects s ON s.coder_user_id=p.owner_id JOIN homes h ON h.coder_user_id=p.owner_id
        LEFT JOIN exchange_bindings e ON e.coder_user_id=p.owner_id
        LEFT JOIN student_project_views v ON v.student_id=p.id AND v.owner_id=p.owner_id WHERE p.owner_id=$1) AS access`, id).Scan(&exchange, &projects)
	// R76 pilots predate managed accounts. Only a verified ready exchange
	// may imply both links for those identities.
	if errors.Is(err, pgx.ErrNoRows) {
		rec, err := s.GetExchangeRecord(ctx, id)
		if err != nil {
			return false, false, err
		}
		ready := rec.ReadyForUse()
		return ready, ready, nil
	}
	return
}

func studentConflict(reason string) *model.Error {
	return model.NewError(model.CodeConflict, "student services changed").WithDetail("reason", reason)
}

// This changes only the permanent standard GPU entitlement. Do not overwrite
// CPU, memory, workspace, disk, premium or separate time-limited approvals.
func applyGPU(ctx context.Context, tx pgx.Tx, owner uuid.UUID, cards int) error {
	var used int
	if err := tx.QueryRow(ctx, `SELECT used_gpu_standard+reserved_gpu_standard FROM ledger WHERE coder_user_id=$1 FOR UPDATE`, owner).Scan(&used); err != nil {
		return err
	}
	if used > cards {
		return studentConflict("student_busy")
	}
	tier := "basic"
	if cards > 0 {
		tier = "gpu"
	}
	tag, err := tx.Exec(ctx, `UPDATE subjects SET tier=$2,updated_at=now()
        WHERE coder_user_id=$1 AND tier IN ('basic','gpu') AND status='active' AND NOT is_admin
        AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=$1)`, owner, tier)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return studentConflict("student_custom")
	}
	tag, err = tx.Exec(ctx, `UPDATE budgets SET gpu_standard=$2,updated_at=now()
        WHERE coder_user_id=$1 AND COALESCE(gpu_premium,0)=0`, owner, cards)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return studentConflict("student_custom")
	}
	return bumpExchangeLedger(ctx, tx, owner)
}

func (s *PG) EditServices(ctx context.Context, id, actor uuid.UUID, version int64, username, action string, options *StudentOptions) error {
	if action == "save" {
		if options == nil {
			return ErrStudentOptions
		}
		if err := options.Validate(); err != nil {
			return err
		}
	} else if options != nil || (action != "graduate" && action != "retry") {
		return ErrStudentOptions
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	// A directory operation might still be changing a name or password.
	// Do not accept graduation until that operation releases the account.
	if action == "graduate" {
		var free bool
		if err := tx.QueryRow(ctx, `SELECT pg_try_advisory_xact_lock(hashtextextended($1, 0))`,
			MemberLock(username)).Scan(&free); err != nil {
			return err
		}
		if !free {
			return studentConflict("student_changed")
		}
	}
	// Lock the subject before the plan, in the same order as quota updates.
	var owner *uuid.UUID
	if err = tx.QueryRow(ctx, `SELECT owner_id FROM student_services WHERE id=$1`, id).Scan(&owner); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ErrNotFound
		}
		return err
	}
	if owner != nil {
		var name string
		if err = tx.QueryRow(ctx, `SELECT username FROM subjects WHERE coder_user_id=$1 FOR UPDATE`, *owner).Scan(&name); err != nil {
			return err
		}
		if name != username || *owner == actor {
			return studentConflict("student_changed")
		}
	}
	var active bool
	if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM subjects JOIN platform_admins USING(coder_user_id)
        WHERE coder_user_id=$1 AND status='active')`, actor).Scan(&active); err != nil {
		return err
	}
	if !active {
		return model.NewError(model.CodeAccessDenied, "administrator required")
	}
	p, err := scanServices(tx.QueryRow(ctx, `SELECT `+serviceColumns+` FROM student_services p
        WHERE p.id=$1 AND p.username=$2 AND p.revision=$3 AND `+studentPredicate+`
        AND (p.leased_until IS NULL OR p.leased_until<=now()) FOR UPDATE OF p`, id, username, version))
	if errors.Is(err, ErrNotFound) {
		return studentConflict("student_changed")
	}
	if err != nil {
		return err
	}
	if (p.Owner == nil) != (owner == nil) || (owner != nil && *owner != *p.Owner) {
		return studentConflict("student_changed")
	}
	if p.Retirement != "" && (action != "retry" || p.Retirement == "graduated") {
		return studentConflict("student_retired")
	}
	stage := "queued"
	settings := p.Settings
	switch action {
	case "graduate":
		if p.Busy {
			return studentConflict("student_busy")
		}
		if p.StorageBusy {
			return studentConflict("student_storage_busy")
		}
		stage, p.Retirement = "checking", "checking"
	case "save":
		settings = *options
		if settings.NeedsDisk() && !p.Compute {
			return studentConflict("student_needs_disk")
		}
		if p.Busy && (((p.Settings.Exchange || p.Observed.Exchange) && !settings.Exchange) || settings.reducesGPU(p.Settings)) {
			return studentConflict("student_busy")
		}
		if owner != nil && p.Settings.HasTraining() && !settings.HasTraining() {
			if err = withdrawTrainingApprovals(ctx, tx, *owner, actor); err != nil {
				return err
			}
		}
		if owner != nil && (settings.GPUs != p.Settings.GPUs || settings.Training != p.Settings.Training) {
			if err = applyGPU(ctx, tx, *owner, settings.GPUs); err != nil {
				return err
			}
		}
	case "retry":
		if p.Retirement != "" {
			stage = p.Retirement
		}
	}
	if _, err = tx.Exec(ctx, `UPDATE student_services SET revision=revision+1,actor_id=$2,settings=$3,
         stage=$4,retirement=$5,next_check=now(),issue='',updated_at=now(),lease=NULL,leased_until=NULL WHERE id=$1`,
		id, actor, settings, stage, p.Retirement); err != nil {
		return err
	}
	if err = appendAuditTx(ctx, tx, model.AuditEvent{Action: "student." + action, ActorID: actor, SubjectID: owner, ResourceType: "student",
		ResourceID: id.String(), Decision: "info", OldState: map[string]any{"services": p.Settings}, NewState: map[string]any{"services": settings}}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
