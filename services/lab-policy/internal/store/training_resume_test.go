package store_test

import (
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/training-hardware/resume"
)

// Go through real preparation, placement and retirement. A single cancelled
// historical task now has both its project contract and observed hardware.
func cancelledRun(t *testing.T) *trainingTest {
	t.Helper()
	x := training(t)
	x.hardware(1)
	x.queue()
	x.observe([]int{0}, nil)
	p := x.poll("starting")
	if p.Placement == nil {
		t.Fatal("missing placement")
	}
	job, pod := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Phase: "train", Event: "bound", JobUID: &job})
	r := model.TrainingReport{Phase: "train", Event: "running", Node: p.Placement.Node, JobUID: &job, PodUID: &pod}
	x.report(r)
	active, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if active.CanResume {
		t.Fatal("live writer")
	}
	_, err = x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	r.Node, r.Event = "", "retired"
	x.report(r)
	parent, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if !parent.CanResume || parent.Status != "cancelled" {
		t.Fatal("not eligible", parent)
	}
	x.spec.GPUTypeID = p.Placement.GPUTypeID
	x.spec.Resume = &resume.Request{JobID: x.id.String(), Argument: "--resume"}
	return x
}

func TestResumeOnlyAfterTrustedCheckpoint(t *testing.T) {
	x := cancelledRun(t)
	parent := x.id
	x.spec.Minutes = 15
	x.submit()
	p := x.poll("preparing")
	if x.id == parent || p.Contract != strings.Repeat("a", 64) || p.Checkpoint != nil {
		t.Fatal("missing source pin", p)
	}
	r := x.bind("prepare")
	r.Event, r.ExitCode, r.Contract = "completed", new(int), p.Contract
	reject := func() {
		t.Helper()
		if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, r, x.now); err == nil {
			t.Fatal("invalid evidence accepted")
		}
	}
	reject()
	r.Checkpoint = &resume.Checkpoint{Path: "../last.pt", Bytes: 123, SHA256: strings.Repeat("b", 64)}
	reject()
	r.Checkpoint.Path = "outputs/checkpoint-19/model-00001-of-00002.safetensors"
	reject()
	r.Checkpoint.Path = "outputs/last.pt"
	r.Contract = strings.Repeat("b", 64)
	reject()
	r.Contract = p.Contract
	x.report(r)
	r.Event, r.Checkpoint = "retired", nil
	x.report(r)
	x.observe([]int{0}, nil)
	resumed := x.poll("starting")
	if !resumed.Checkpoint.Matches(resumed.Spec.Resume) || resumed.Spec.Resume.JobID != parent.String() {
		t.Fatal("lost receipt")
	}
	history, err := x.st.TrainingHistory(x.ctx, x.owner)
	x.check(err)
	if len(history) != 2 || history[1].ID != parent || history[1].Checkpoint != nil || !history[1].CanResume || history[0].CanResume || history[0].Checkpoint.Path != "outputs/last.pt" {
		t.Fatal(history)
	}
}

func TestResumeIncompleteComponentNeverCharges(t *testing.T) {
	x := cancelledRun(t)
	x.spec.Resume.Path = "outputs/checkpoint-19/model-00001-of-00002.safetensors"
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("accepted a single shard")
	}
	x.balance(0, 0, 2)

	// Emulate a receipt already queued by the previous release. Dispatch
	// must refuse it even when the owner still has quota.
	x.spec.Resume.Path = ""
	x.submit()
	x.sql(`UPDATE training_jobs SET status='queued',ready_at=created_at,
	    resume_checkpoint=jsonb_build_object('path','outputs/checkpoint-19/optimizer.pt',
	    'bytes',123,'sha256',repeat('a',64)) WHERE id=$1`, x.id)
	x.observe([]int{0}, nil)
	x.poll("")
	job, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if job.Status != "failed" || job.Reason != "checkpoint_invalid" || job.StartedAt != nil {
		t.Fatal("legacy selection was not refused", job)
	}
	x.balance(0, 0, 2)
}

func TestResumeGuards(t *testing.T) {
	x := cancelledRun(t)
	deny := func(spec model.TrainingSpec) {
		t.Helper()
		if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), spec, x.now); err == nil {
			t.Fatal("unauthorized resume")
		}
	}
	for _, edit := range []func(*model.TrainingSpec){
		func(s *model.TrainingSpec) { s.Args = []string{"--epochs", "100"} },
		func(s *model.TrainingSpec) { s.Input = "other" },
		func(s *model.TrainingSpec) { s.GPUTypeID = "" },
		func(s *model.TrainingSpec) { s.Script = "other.py" },
		func(s *model.TrainingSpec) { s.Launcher = "python" },
		func(s *model.TrainingSpec) { s.Project = "changed" },
		func(s *model.TrainingSpec) { s.Requirements = true },
		func(s *model.TrainingSpec) { s.Resume = &resume.Request{JobID: uuid.NewString(), Argument: "--resume"} },
	} {
		s := x.spec
		edit(&s)
		deny(s)
	}
	// A different owner cannot address the row by guessing its UUID.
	other := uuid.New()
	_, err := x.st.EnsureSubject(x.ctx, other, "other-student", "")
	x.check(err)
	x.sql("UPDATE training_jobs SET owner_id=$1 WHERE id=$2", other, x.id)
	deny(x.spec)
	x.sql("UPDATE training_jobs SET owner_id=$1,retained_pin=$2 WHERE id=$3", x.owner, strings.Repeat("e", 64), x.id)
	deny(x.spec)
	x.sql("UPDATE training_jobs SET retained_pin='',posix_uid=posix_uid+1 WHERE id=$1", x.id)
	deny(x.spec)
	x.sql("UPDATE training_jobs SET posix_uid=posix_uid-1,volume_name=$1 WHERE id=$2", "pvc-"+uuid.NewString(), x.id)
	deny(x.spec)
}

func TestResumeEligibilityForLegacySources(t *testing.T) {
	x := cancelledRun(t)
	check := func(expected bool) {
		t.Helper()
		job, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
		x.check(err)
		if job.CanResume != expected {
			t.Fatal("unexpected eligibility", job)
		}
	}
	x.sql(`UPDATE training_jobs SET snapshot_version=0 WHERE id=$1`, x.id)
	check(true) // Original custom projects may still reproduce their digest.
	x.sql(`UPDATE training_jobs SET spec=spec || '{"args":["--resume=old"]}' WHERE id=$1`, x.id)
	check(false)
	x.sql(`UPDATE training_jobs SET spec=spec || '{"args":[],"project_source":"example","project":"linear"}' WHERE id=$1`, x.id)
	check(false) // The earlier built-in script has no checkpoint protocol.
	x.sql(`UPDATE training_jobs SET snapshot_version=1 WHERE id=$1`, x.id)
	check(true)
}
