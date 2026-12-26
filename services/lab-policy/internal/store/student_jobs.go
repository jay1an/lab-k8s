package store

import (
	"context"
	"errors"
	"slices"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/model"
)

// Only the private operator may see a job. A short lease fences stale
// replies, including replies for a previous revision of the same user.
type ServiceJob struct {
	StudentServices
	ProjectView *ProjectView `json:"project_view,omitempty"`
	Lease       uuid.UUID    `json:"lease"`
	DirectoryID uuid.UUID    `json:"idp_id"`
	Actor       uuid.UUID    `json:"actor"`
	HomeReady   bool         `json:"home_ready"`
	UID         int          `json:"uid"`
	Volume      string       `json:"volume"`
	Active      bool         `json:"active"`
	Enrolled    bool         `json:"enrolled"`
}

// A consumer takes at most twelve leases per run. Give an already-frozen
// account its closing pass before starting more work. For all other due
// requests use a bounded head start: an old wait for first login eventually
// outranks new arrivals. This affects order only, never the retry/lease gates.
const studentClaimOrder = `(p.stage='retiring') DESC,
    p.next_check - CASE
        WHEN p.retirement IN ('retiring','checking') THEN interval '8 minutes'
        WHEN p.stage='queued' THEN interval '3 minutes'
        WHEN p.stage IN ('disk','retry') THEN interval '90 seconds'
        ELSE interval '0'
    END, p.next_check, p.id`

// Do not combine the cohort scan with optional id/username predicates.
// Once prepared, a generic plan can estimate a full intake as one student
// and repeatedly scan all registrations. Targeted runs use unique keys.
const claimableStudents = `SELECT ` + serviceColumns + ` FROM student_services p
    WHERE p.stage NOT IN ('ready','blocked','graduated') AND ` + studentPredicate + `
    AND (p.leased_until IS NULL OR p.leased_until<=now())`

const dueStudents = claimableStudents + ` AND p.next_check<=now()
    AND NOT (p.stage='portal' AND p.owner_id IS NULL)`
const nextStudent = dueStudents + ` ORDER BY ` + studentClaimOrder + ` LIMIT 1 FOR UPDATE OF p SKIP LOCKED`

func pickStudent(ctx context.Context, tx pgx.Tx, id *uuid.UUID, pilot string) pgx.Row {
	const lock = ` FOR UPDATE OF p SKIP LOCKED`
	switch {
	case id != nil:
		// An explicit retry can run before the next poll, never before lease expiry.
		return tx.QueryRow(ctx, claimableStudents+` AND p.id=$1 AND ($2='' OR p.username=$2)`+lock, id, pilot)
	case pilot != "":
		return tx.QueryRow(ctx, dueStudents+` AND p.username=$1`+lock, pilot)
	default:
		return tx.QueryRow(ctx, nextStudent)
	}
}

func (s *PG) ClaimStudent(ctx context.Context, id *uuid.UUID, pilot string) (*ServiceJob, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	p, err := scanServices(pickStudent(ctx, tx, id, pilot))
	if errors.Is(err, ErrNotFound) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	j := ServiceJob{StudentServices: p, Lease: uuid.New()}
	if err = tx.QueryRow(ctx, `UPDATE student_services SET lease=$2,leased_until=now()+interval '6 minutes'
        WHERE id=$1 RETURNING idp_id,actor_id`,
		p.ID, j.Lease).Scan(&j.DirectoryID, &j.Actor); err != nil {
		return nil, err
	}
	if j.Owner != nil {
		if j.ProjectView, err = readProjectView(ctx, tx, p); err != nil {
			return nil, err
		}
		if err = tx.QueryRow(ctx, `SELECT s.status='active',h.status='READY' AND h.initialized AND h.uid=h.gid
            AND h.backend_kind='longhorn' AND h.volume_name<>'' AND COALESCE(ns.ready AND NOT ns.suspended,false),
            COALESCE(h.uid,0),h.volume_name,EXISTS(SELECT FROM student_enrollments WHERE owner_id=$1)
            FROM subjects s JOIN homes h USING(coder_user_id) LEFT JOIN namespace_status ns USING(coder_user_id)
            WHERE s.coder_user_id=$1`, *j.Owner).Scan(&j.Active, &j.HomeReady, &j.UID, &j.Volume, &j.Enrolled); err != nil {
			return nil, err
		}
	}
	return &j, tx.Commit(ctx)
}

type ServiceLease struct {
	ID       uuid.UUID `json:"id"`
	Lease    uuid.UUID `json:"lease"`
	Revision int64     `json:"revision"`
}

func (l ServiceLease) lock(ctx context.Context, tx pgx.Tx) (StudentServices, error) {
	if l.ID == uuid.Nil || l.Lease == uuid.Nil || l.Revision < 1 {
		return StudentServices{}, ErrConflict
	}
	p, err := scanServices(tx.QueryRow(ctx, `SELECT `+serviceColumns+` FROM student_services p
        WHERE id=$1 AND lease=$2 AND revision=$3 AND leased_until>now() AND `+studentPredicate+` FOR UPDATE OF p`,
		l.ID, l.Lease, l.Revision))
	if errors.Is(err, ErrNotFound) {
		return p, ErrConflict
	}
	return p, err
}

type ServiceReport struct {
	ServiceLease
	Stage          string          `json:"stage"`
	Issue          string          `json:"issue"`
	Observed       *ServiceReceipt `json:"observed"`
	PapersClear    bool            `json:"papers_clear"`
	Idle           bool            `json:"idle"`
	IdentityClosed bool            `json:"identity_closed"`
	MountsClosed   bool            `json:"mounts_closed"`
	DataRetained   bool            `json:"data_retained"`
}

func (s *PG) ReportServices(ctx context.Context, in ServiceReport) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	// Same subject-before-settings order as enrollment and administrator edits.
	if in.Stage == "retiring" || in.Stage == "graduated" {
		if err = lockStudentOwner(ctx, tx, in.ID); err != nil {
			return err
		}
	}
	p, err := in.lock(ctx, tx)
	if err != nil {
		return err
	}
	var actor uuid.UUID
	if err = tx.QueryRow(ctx, `SELECT actor_id FROM student_services WHERE id=$1`, p.ID).Scan(&actor); err != nil {
		return err
	}
	view, err := readProjectView(ctx, tx, p)
	if err != nil {
		return err
	}
	previous := p.Stage
	before := p.Observed
	switch in.Issue {
	case "", "running", "identity", "permission", "workspace", "training", "mount", "occupied", "advisor", "unavailable", "storage", "credentials", "changed", "verification",
		"papers_review", "papers_returned", "papers_queued", "papers_failed", "papers_unavailable":
	default:
		return ErrStudentOptions
	}
	if in.Observed != nil {
		o := in.Observed
		if o.Projects && !o.Exchange && view == nil || o.Projects && !p.Settings.Projects && !p.Observed.Projects ||
			o.Exchange && !p.Settings.Exchange && !p.Observed.Exchange || (!slices.Equal(o.Advisors, p.Settings.Advisors) && !slices.Equal(o.Advisors, p.Observed.Advisors)) ||
			o.Training && (p.Owner == nil || !p.Settings.HasTraining() && !p.Observed.Training) {
			return ErrConflict
		}
		p.Observed = *o
	}
	switch in.Stage {
	case "renew":
		if _, err = tx.Exec(ctx, `UPDATE student_services SET leased_until=now()+interval '6 minutes' WHERE id=$1`, in.ID); err != nil {
			return err
		}
		return tx.Commit(ctx)
	case "retiring":
		if p.Retirement != "checking" || !in.PapersClear || !in.Idle || p.Busy || p.StorageBusy || in.Issue != "" {
			return ErrConflict
		}
		if p.Owner != nil {
			if err = freezeStudent(ctx, tx, *p.Owner, actor); err != nil {
				return err
			}
		}
		p.Retirement = "retiring"
	case "graduated":
		if view != nil || p.Retirement != "retiring" || !in.PapersClear || !in.Idle || !in.IdentityClosed || !in.MountsClosed ||
			!in.DataRetained || p.Busy || p.StorageBusy || in.Issue != "" {
			return ErrConflict
		}
		if p.Owner != nil {
			var ok bool
			if err = tx.QueryRow(ctx, `SELECT s.status='suspended' AND NOT EXISTS(SELECT FROM exchange_bindings WHERE coder_user_id=$1
                  AND (enabled OR identity_active OR phase<>'revoked')) FROM subjects s WHERE s.coder_user_id=$1`, *p.Owner).Scan(&ok); err != nil {
				return err
			}
			if !ok {
				return ErrConflict
			}
		}
		p.Retirement = "graduated"
		p.Observed = ServiceReceipt{}
	case "blocked", "retry":
		if in.Issue == "" {
			return ErrConflict
		}
		// A busy account must require a new, explicit graduation after stop.
		if p.Retirement == "checking" {
			p.Retirement = ""
			in.Stage = "blocked"
		}
	case "portal", "cloud", "teacher", "disk", "ready":
		if p.Retirement != "" || in.Issue != "" {
			return ErrConflict
		}
		if in.Stage == "ready" {
			if (view != nil) != (p.Settings.Projects && !p.Settings.Exchange) {
				return ErrConflict
			}
			if p.Observed.Exchange != p.Settings.Exchange || p.Observed.Projects != p.Settings.Projects ||
				!slices.Equal(p.Observed.Advisors, p.Settings.Advisors) || p.Observed.Training != p.Settings.HasTraining() ||
				p.Settings.NeedsDisk() && p.Owner == nil {
				return ErrConflict
			}
			if p.Owner != nil {
				var ok bool
				if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT FROM exchange_bindings WHERE coder_user_id=$1
                    AND enabled AND phase='ready')=$2 AND ($2 OR NOT EXISTS(SELECT FROM exchange_bindings
                    WHERE coder_user_id=$1 AND enabled))`, *p.Owner, p.Settings.Exchange).Scan(&ok); err != nil {
					return err
				}
				if !ok {
					return ErrConflict
				}
			}
		}
	default:
		return ErrStudentOptions
	}
	_, err = tx.Exec(ctx, `UPDATE student_services SET stage=$2,issue=$3,observed=$4,retirement=$5,
         next_check=now()+CASE WHEN $2='retiring' THEN interval '0' ELSE interval '55 seconds' END,
         updated_at=now(),lease=NULL,leased_until=NULL,completed_at=CASE WHEN $2='graduated' THEN now() END WHERE id=$1`,
		p.ID, in.Stage, in.Issue, p.Observed, p.Retirement)
	if err != nil {
		return err
	}
	if p.Owner != nil && (p.Observed.Training != before.Training || p.Observed.Exchange != before.Exchange || p.Observed.Projects != before.Projects) {
		if err = bumpExchangeLedger(ctx, tx, *p.Owner); err != nil {
			return err
		}
	}
	if previous != in.Stage || p.Issue != in.Issue {
		err = appendAuditTx(ctx, tx, model.AuditEvent{Action: "student." + in.Stage, ActorID: actor, SubjectID: p.Owner,
			ResourceType: "student", ResourceID: p.ID.String(), Decision: "info", Reason: in.Issue, NewState: map[string]any{"revision": p.Revision}})
		if err != nil {
			return err
		}
	}
	return tx.Commit(ctx)
}

func freezeStudent(ctx context.Context, tx pgx.Tx, owner, actor uuid.UUID) error {
	if owner == actor {
		return ErrConflict
	}
	tag, err := tx.Exec(ctx, `UPDATE subjects SET status='suspended',updated_at=now()
        WHERE coder_user_id=$1 AND NOT is_admin AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=$1)
        AND EXISTS(SELECT FROM platform_admins JOIN subjects USING(coder_user_id) WHERE coder_user_id=$2 AND status='active')`, owner, actor)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrConflict
	}
	if _, err = tx.Exec(ctx, `UPDATE budgets SET gpu_standard=0,gpu_premium=0,updated_at=now() WHERE coder_user_id=$1`, owner); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE grants SET revoked_at=now(),revoke_reason='graduation' WHERE subject_id=$1 AND revoked_at IS NULL AND valid_until>now()`, owner); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE access_requests SET status='CANCELLED',decision_actor=$2,decision_reason='graduation',decided_at=now(),updated_at=now()
        WHERE subject_id=$1 AND status='PENDING'`, owner, actor); err != nil {
		return err
	}
	return bumpExchangeLedger(ctx, tx, owner)
}
