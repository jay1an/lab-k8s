package store

import (
	"context"
	"errors"
	"regexp"
	"slices"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
)

// Admission, scheduling and reconciliation read the same plan. A read never
// grants a new charge. A missing observer or a stale report never refunds one.
func (s *PG) PollTraining(ctx context.Context, scope TrainingScope, now time.Time) ([]model.TrainingPlan, error) {
	rows, err := s.pool.Query(ctx, `SELECT id FROM training_jobs WHERE finished_at IS NULL
 ORDER BY CASE WHEN phase<>'' THEN 0 WHEN status='queued' THEN 1 ELSE 2 END,ready_at,created_at,id`)
	if err != nil {
		return nil, err
	}
	ids, err := pgx.CollectRows(rows, pgx.RowTo[uuid.UUID])
	if err != nil {
		return nil, err
	}
	out := []model.TrainingPlan{}
	var firstErr error
	for _, id := range ids {
		p, err := s.advanceTraining(ctx, id, scope, true, nil, now)
		if err != nil {
			if firstErr == nil && !errors.Is(err, ErrNotFound) {
				firstErr = err
			}
			continue
		}
		if p.Phase != "" {
			out = append(out, *p)
		}
	}
	if len(out) == 0 && firstErr != nil {
		return nil, firstErr
	}
	return out, nil
}

func (s *PG) TrainingPlan(ctx context.Context, id uuid.UUID, scope TrainingScope, now time.Time) (*model.TrainingPlan, error) {
	return s.advanceTraining(ctx, id, scope, false, nil, now)
}

func (s *PG) ReportTraining(ctx context.Context, id uuid.UUID, scope TrainingScope, r model.TrainingReport, now time.Time) (*model.TrainingPlan, error) {
	return s.advanceTraining(ctx, id, scope, false, &r, now)
}

func (s *PG) advanceTraining(ctx context.Context, id uuid.UUID, scope TrainingScope, dispatch bool, r *model.TrainingReport, now time.Time) (*model.TrainingPlan, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback(ctx)
	var owner uuid.UUID
	if err := tx.QueryRow(ctx, `SELECT owner_id FROM training_jobs WHERE id=$1`, id).Scan(&owner); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	env, err := trainingOwner(ctx, tx, owner)
	if err != nil {
		return nil, err
	}
	p, err := scanTraining(tx.QueryRow(ctx, `SELECT `+trainingColumns+` FROM training_jobs WHERE id=$1 AND owner_id=$2 FOR UPDATE`, id, owner))
	if err != nil {
		return nil, err
	}
	if p.FinishedAt != nil {
		return p, nil
	}
	old := *p
	if p.Status != "stopping" || p.Outcome == "queued" {
		allowed, err := exchangeStillAllowed(ctx, tx, p, scope)
		if err != nil {
			return nil, err
		}
		eligible := scope.Owners[owner]
		if scope.ManagedStudents {
			eligible, err = studentTraining(ctx, tx, owner)
			if err != nil {
				return nil, err
			}
		}
		switch {
		case !allowed || !eligible || !scope.InputAllowed(owner, p.Spec) || env.allowed() != nil || *env.home.UID != p.UID || env.home.VolumeName != p.Volume:
			stopTraining(p, "cancelled", "access_changed", now)
		case p.Deadline != nil && !now.Before(*p.Deadline):
			stopTraining(p, "timed_out", "deadline", now)
			// A rejected peer Job may never have a Pod to report Pending.
		// Apply the same startup limit to the whole distributed task.
		case p.Status == "starting" && p.Pair != nil && p.Deadline != nil &&
			now.Sub(p.Deadline.Add(-time.Duration(p.PhaseSeconds)*time.Second)) >= 2*time.Minute:
			stopTraining(p, "failed", "schedule_failed", now)
		case p.Phase == "train" && (!env.authorized(p, now) || !slices.Equal(scope.claims(owner, p.Spec), p.Claims)):
			stopTraining(p, "cancelled", "access_changed", now)
		case p.Phase == "" && !now.Before(queueDeadline(p.CreatedAt)):
			stopTraining(p, "timed_out", "queue_timeout", now)
		case p.Phase == "" && dispatch:
			if err := env.dispatch(ctx, tx, p, scope, now); err != nil {
				return nil, err
			}
		}
	}
	if r != nil {
		if err := env.report(ctx, tx, p, *r, now); err != nil {
			return nil, err
		}
		captureTraining(ctx, tx, p, *r, now)
	}
	if err := saveTraining(ctx, tx, &old, p, now); err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	// A snapshot can see a scheduled Pod before Runtime confirms its UID.
	// Request fresh evidence after the first binding and final retirement,
	// never on CPU preparation, a log update, or an uncommitted report.
	p.GPUPodChanged = r != nil && old.Phase == "train" &&
		((old.PodUID == nil && p.PodUID != nil) || p.Phase == "" ||
			old.Pair != nil && old.Pair.PodUID == nil && p.Pair.PodUID != nil)
	return p, nil
}

func (e *trainingEnv) authorized(p *model.TrainingPlan, now time.Time) bool {
	spec := p.Charge()
	pool, _ := model.PoolFor(spec)
	if !e.pools[pool].Open {
		return false
	}
	count := p.Spec.Cards()
	base := e.account.GPUCards(pool).Base
	if p.GrantID == nil {
		return base >= count && (e.allowance == nil || p.Spec.Minutes <= e.allowance.MaxMinutes)
	}
	for _, g := range e.grants {
		if g.ID != *p.GrantID {
			continue
		}
		if g.Pool != pool || g.WorkspaceID != nil {
			return false
		}
		if g.GPUScope == model.TrainingGrant {
			return validJobGrant(g, p, now)
		}
		if !grantTimeValid(g, now) {
			return false
		}
		maxCards := g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
		switch g.GPUScope {
		case "tier":
			return base >= count && maxCards >= count
		case "tier_extra":
			return p.Extra <= maxCards && base >= count-p.Extra
		default:
			return spec.GPUTypeID == g.MaxSpec.GPUTypeID && spec.Fits(g.MaxSpec)
		}
	}
	return false
}

// Admission and dispatch use the same set of authorized (model, image) pairs.
// Temporary pressure on the ledger or on one host should queue, not cancel.
func (e *trainingEnv) eligible(s model.TrainingSpec, now time.Time) ([]model.TrainingProfile, *model.Error) {
	var profiles []model.TrainingProfile
	denied := model.NewError(model.CodeValidationFailed, "unavailable training profile").WithDetail("reason", "training_hardware")
	for _, profile := range s.Candidates() {
		if d := e.trainDecision(s.Charge(profile), s, now, true); d.Allow {
			profiles = append(profiles, profile)
		} else {
			denied = d.Err
		}
	}
	if len(profiles) == 0 {
		return nil, denied
	}
	return profiles, nil
}

func (e *trainingEnv) dispatch(ctx context.Context, tx pgx.Tx, p *model.TrainingPlan, scope TrainingScope, now time.Time) error {
	// A queued request may have been accepted by an older Policy. Refuse an
	// incomplete selection before reserving resources or spending a grant.
	if r := p.Spec.Resume; r != nil && (!r.Valid(p.Spec.Args) || (p.Status == "queued" && !p.Checkpoint.Matches(r))) {
		stopTraining(p, "failed", "checkpoint_invalid", now)
		return nil
	}
	profiles, denied := e.eligible(p.Spec, now)
	if denied != nil {
		stopTraining(p, "cancelled", "access_changed", now)
		return nil
	}
	// A Runtime release changes the exact command embedded in new Jobs.
	// Serialize only the start of a phase with that switch. Keep the lock
	// until commit so the operator's idle check sees every earlier charge.
	// A busy release must not prevent submission, cancellation or retirement.
	var ready bool
	if err := tx.QueryRow(ctx, `SELECT pg_try_advisory_xact_lock_shared(
		'training_jobs'::regclass::oid::int, hashtext('lab-policy/training-dispatch'))`).Scan(&ready); err != nil {
		return err
	}
	if !ready {
		return nil
	}
	phase, seconds := "prepare", 300
	spec := p.Spec.Resources(phase)
	d := e.evaluate(spec, now, false)
	var extra int
	if p.Status == "queued" {
		phase, seconds = "train", p.Spec.Minutes*60
		p.Reason = "waiting_for_quota"
		var selected bool
		for _, profile := range profiles {
			spec = p.Spec.Charge(profile)
			extra, seconds = 0, p.Spec.Minutes*60
			d = e.trainDecision(spec, p.Spec, now, false)
			if !d.Allow {
				continue
			}
			p.Reason = "waiting_for_gpu"
			var placement *model.TrainingPlacement
			if p.Spec.HardwareRequested() {
				capacity, err := loadTrainingCapacity(ctx, tx, profile, now, true)
				if err != nil {
					return err
				}
				var wait string
				placement, wait = capacity.place(p.Spec)
				if placement == nil {
					p.Reason = wait
					continue
				}
			}
			pool, _ := model.PoolFor(spec)
			if d.GrantID != nil {
				kind, err := lockTrainingGrant(ctx, tx, *d.GrantID, p.Owner, seconds, now)
				if err != nil {
					if errors.Is(err, pgx.ErrNoRows) {
						stopTraining(p, "cancelled", "access_changed", now)
						return nil
					}
					return err
				}
				if kind == "tier_extra" {
					var err error
					extra, err = extraCardsTx(ctx, tx, e.account, p.Owner, pool, spec)
					if err != nil {
						return err
					}
				}
			}
			if err := takeGPUTypeTx(ctx, tx, spec, pool, now); err != nil {
				if x, ok := err.(*model.Error); ok && x.Code == model.CodeQuotaExceeded {
					continue
				}
				return err
			}
			p.Placement = placement
			if p.Spec.Hosts() == 2 {
				p.Pair = &model.TrainingPair{}
			}
			p.Claims = scope.claims(p.Owner, p.Spec)
			selected = true
			break
		}
		if !selected {
			return nil
		}
	} else if !d.Allow {
		p.Reason = "waiting_for_quota"
		return nil
	} else if p.Spec.PublicInput() {
		// Check only this folder on CPU before charging any cards.
		p.Claims = []string{p.Spec.InputSource}
	}
	// A dispatch immediately holds the resources. These charges do not count
	// as workspaces and never expire without an independent retirement report.
	if x := d.Effective.Reserve(spec, false); x != nil {
		return x
	}
	if x := d.Effective.Commit(spec, false); x != nil {
		return x
	}
	if err := writeAccountTx(ctx, tx, p.Owner, d.Effective); err != nil {
		return err
	}
	if d.GrantID != nil {
		if _, err := tx.Exec(ctx, `UPDATE grants SET uses_consumed=uses_consumed+1,
            dispatched_at=CASE WHEN gpu_scope='training' THEN $2::timestamptz ELSE NULL END WHERE id=$1`, *d.GrantID, now); err != nil {
			return err
		}
	}
	deadline := now.Add(time.Duration(seconds) * time.Second)
	p.Phase, p.Deadline, p.PhaseSeconds, p.Reason = phase, &deadline, seconds, ""
	p.Extra, p.GrantID = extra, d.GrantID
	if phase == "prepare" {
		p.Status = "preparing"
	} else {
		p.Status = "starting"
	}
	return nil
}

var trainingDigest = regexp.MustCompile("^[0-9a-f]{64}$")
var trainingReason = regexp.MustCompile("^[a-z][a-z0-9_]{0,55}$")

func (e *trainingEnv) report(ctx context.Context, tx pgx.Tx, p *model.TrainingPlan, r model.TrainingReport, now time.Time) error {
	conflict := model.NewError(model.CodeConflict, "training phase or execution identity changed")
	invalid := model.NewError(model.CodeValidationFailed, "invalid training report")
	if r.Checkpoint != nil && (p.Spec.Resume == nil || r.Phase != "prepare" || r.Event != "completed" || !r.Checkpoint.Matches(p.Spec.Resume)) {
		return invalid
	}
	if r.Phase == "" || r.Phase != p.Phase {
		return conflict
	}
	if (r.JobUID != nil && *r.JobUID == uuid.Nil) || (r.PodUID != nil && *r.PodUID == uuid.Nil) ||
		(r.PodUID != nil && r.JobUID == nil) || len(r.LogTail) > 16384 || strings.ContainsRune(r.LogTail, 0) ||
		(r.ExitCode != nil && (*r.ExitCode < 0 || *r.ExitCode > 255)) || (r.Reason != "" && !trainingReason.MatchString(r.Reason)) {
		return invalid
	}
	member, err := registerReceipt(p, r)
	if err != nil {
		return err
	}
	if r.Event == "retired" {
		if p.Status != "stopping" || p.Outcome == "" || !sameUUID(*member.job, r.JobUID) || !sameUUID(*member.pod, r.PodUID) {
			return conflict
		}
		if !member.mark(p, "retired") {
			return nil
		}
		spec := p.Charge()
		if err := e.account.ReleaseUsage(spec, false); err != nil {
			return err
		}
		if err := writeAccountTx(ctx, tx, p.Owner, e.account); err != nil {
			return err
		}
		if err := releaseGPUTypeTx(ctx, tx, spec); err != nil {
			return err
		}
		p.Phase, p.Status, p.Outcome = "", p.Outcome, ""
		p.Deadline, p.PhaseSeconds = nil, 0
		if p.Status == "queued" {
			p.ReadyAt = &now
			p.JobUID, p.PodUID, p.GrantID, p.ExitCode = nil, nil, nil, nil
			p.LogTail = ""
		} else {
			p.FinishedAt = &now
		}
		return nil
	}
	if r.Event == "bound" {
		if r.JobUID == nil || r.PodUID != nil {
			return invalid
		}
		*member.job = r.JobUID
		return nil
	}
	if r.Event != "failed" && (r.PodUID == nil || *member.job == nil) {
		return conflict
	}
	if r.JobUID != nil && *member.job == nil {
		return conflict
	}
	if r.PodUID != nil {
		*member.pod = r.PodUID
	}
	member.recordLog(p, r.LogTail)
	if p.Status == "stopping" {
		return nil
	}
	switch r.Event {
	case "observed":
	case "running":
		if p.Phase == "train" && member.mark(p, "running") && p.StartedAt == nil {
			p.StartedAt = &now
			p.Status = "running"
		}
	case "completed":
		if r.ExitCode == nil || *r.ExitCode != 0 {
			return invalid
		}
		if !member.mark(p, "completed") {
			return nil
		}
		p.ExitCode = r.ExitCode
		if p.Phase == "prepare" {
			if !trainingDigest.MatchString(r.Contract) {
				return invalid
			}
			if p.Spec.Resume != nil {
				if p.Contract != r.Contract || r.Checkpoint == nil {
					return invalid
				}
				p.Checkpoint = r.Checkpoint
			}
			p.Contract = r.Contract
			stopTraining(p, "queued", "", now)
		} else {
			stopTraining(p, "succeeded", "", now)
		}
	case "failed":
		if r.Reason == "" {
			return invalid
		}
		p.ExitCode = r.ExitCode
		end := "failed"
		if r.Reason == "deadline" {
			end = "timed_out"
		}
		stopTraining(p, end, r.Reason, now)
	default:
		return invalid
	}
	return nil
}

func sameUUID(a, b *uuid.UUID) bool {
	return (a == nil && b == nil) || (a != nil && b != nil && *a == *b)
}
