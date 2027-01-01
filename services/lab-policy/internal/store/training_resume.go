package store

import (
	"context"
	"errors"
	"reflect"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/training-hardware/resume"
)

// History describes eligibility, not the current contents of a personal disk.
// Only CPU preparation may confirm a checkpoint. Older unplaced launches have
// no provable GPU/image identity, so they remain eligible for rerun only.
func resumeCandidate(p *model.TrainingPlan) bool {
	if p.FinishedAt == nil || p.Phase != "" || !trainingDigest.MatchString(p.Contract) || p.Placement == nil ||
		!p.Placement.Confirmed || (p.Spec.Hosts() == 2 && (p.Placement.Peer == nil || !p.Placement.Peer.Confirmed)) {
		return false
	}
	if p.StartedAt == nil && p.Status != "succeeded" && p.Reason != "script_error" && p.Reason != "oom" {
		return false
	}
	// The original examples wrote weights only. For custom commands, an
	// existing resume option would conflict even with an environment handoff.
	request := resume.Request{JobID: p.ID.String(), Argument: "env"}
	if (p.Spec.ProjectSource == model.TrainingExample && p.SnapshotVersion < 1) || !request.Valid(p.Spec.Args) {
		return false
	}
	for _, profile := range p.Spec.Candidates() {
		if profile.GPUTypeID == p.Placement.GPUTypeID && profile.ImageDigest == p.Placement.ImageDigest &&
			profile.Environment == p.Placement.Environment && profile.GPUTier == p.Placement.GPUTier {
			return true
		}
	}
	return false
}

// A previous automatic selection now identifies one certified GPU model and
// image. Placement may choose different hosts, never a different world size.
// A new time/CPU/memory budget and a new authorization are independent.
func sameRun(parent *model.TrainingPlan, child model.TrainingSpec) bool {
	prev := parent.Spec
	if prev.ApprovalID != nil && sameUUID(prev.ApprovalID, child.ApprovalID) {
		return false
	}
	// Older one-card rows may omit the count or store null for empty args.
	// These are the same normalizations as a fresh public submission.
	if prev.Cards() == 1 && child.Cards() == 1 {
		prev.GPUCount = child.GPUCount
	}
	if len(prev.Args) == 0 && len(child.Args) == 0 {
		prev.Args = child.Args
	}
	prev.ApprovalID, prev.Resume = child.ApprovalID, child.Resume
	prev.CPU, prev.MemoryGiB, prev.Minutes = child.CPU, child.MemoryGiB, child.Minutes
	prev.GPUTypeID, prev.Environment = parent.Placement.GPUTypeID, parent.Placement.Environment
	return reflect.DeepEqual(prev, child)
}

// Called under the same owner lock as submission. Never look up an arbitrary
// job then report its state to a different owner. The original contract is a
// pin, not permission to use the files or the original one-shot grant.
func resumeContract(ctx context.Context, tx pgx.Tx, env *trainingEnv, owner uuid.UUID, spec model.TrainingSpec, ref *model.TrainingExchangeRef) (string, error) {
	if spec.Resume == nil {
		return "", nil
	}
	parent, err := scanTraining(tx.QueryRow(ctx, `SELECT `+trainingColumns+` FROM training_jobs
        WHERE owner_id=$1 AND id=$2 AND retained_pin=COALESCE((SELECT retained_pin
            FROM training_bindings WHERE owner_id=$1 AND volume_name=$3),'')`, owner, uuid.MustParse(spec.Resume.JobID), env.home.VolumeName))
	if err != nil && !errors.Is(err, ErrNotFound) {
		return "", err
	}
	if parent == nil || !resumeCandidate(parent) || parent.UID != *env.home.UID || parent.Volume != env.home.VolumeName ||
		!reflect.DeepEqual(parent.Exchange, ref) {
		return "", model.NewError(model.CodeConflict, "resume source unavailable").WithDetail("reason", "training_resume_unavailable")
	}
	if !sameRun(parent, spec) {
		return "", model.NewError(model.CodeValidationFailed, "resume must preserve the original workload").WithDetail("reason", "training_resume_mismatch")
	}
	return parent.Contract, nil
}
