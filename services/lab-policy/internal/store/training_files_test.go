package store_test

import (
	"testing"

	"lab.internal/lab-policy/internal/model"
)

func (x *trainingTest) fileState(state string, canResume bool) {
	x.Helper()
	job, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	page, err := x.st.TrainingHistory(x.ctx, x.owner)
	x.check(err)
	for _, j := range page {
		if j.ID == x.id {
			if job.FileState != state || j.FileState != state || job.CanResume != canResume || j.CanResume != canResume {
				x.Fatalf("file state detail/history %q/%q, can resume %t/%t", job.FileState, j.FileState, job.CanResume, j.CanResume)
			}
			return
		}
	}
	x.Fatal("missing from own history")
}

func TestTrainingFilesAfterPreparation(t *testing.T) {
	x := training(t)
	x.submit()
	_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	x.fileState("", false)

	y := training(t)
	y.queue()
	y.fileState("", false)
	_, err = y.st.CancelTraining(y.ctx, y.owner, y.id, y.now)
	y.check(err)
	y.fileState("prepared", false)
}

func TestTrainingFileHintsRequireRetirement(t *testing.T) {
	for reason, expected := range map[string]string{
		"checkpoint_missing": "", "bad_path": "", "dependency_failed": "prepared",
		"storage_error": "possible", "deadline": "possible",
	} {
		t.Run(reason, func(t *testing.T) {
			x := training(t)
			x.submit()
			x.poll("preparing")
			r := x.bind("prepare")
			r.Event, r.Reason = "failed", reason
			x.report(r)
			x.fileState("", false)
			r.Event, r.Reason = "retired", ""
			x.report(r)
			x.fileState(expected, false)
		})
	}
}

func TestTrainingFileSourceProtectedUntilChildRetires(t *testing.T) {
	x := cancelledRun(t)
	parent := *x
	parent.fileState("", true)
	x.submit()
	parent.fileState("in_use", true)
	x.poll("preparing")
	r := x.bind("prepare")
	_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	parent.fileState("in_use", true)
	x.fileState("", false)
	x.report(model.TrainingReport{Phase: "prepare", Event: "retired", JobUID: r.JobUID, PodUID: r.PodUID})
	parent.fileState("", true)
	x.fileState("possible", false)
}
