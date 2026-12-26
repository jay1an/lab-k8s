package httpapi

import (
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestReleasedLeaseNeedsOneConsecutiveStop(t *testing.T) {
	startID := uuid.New()
	binding := &model.WorkspaceBinding{WorkspaceID: uuid.New(), CoderUserID: uuid.New(), TemplateVersionID: uuid.New(), BuildID: &startID}
	start := coder.Build{ID: startID, WorkspaceID: binding.WorkspaceID, WorkspaceOwnerID: binding.CoderUserID,
		BuildNumber: 6, Transition: "start", Status: "running", TemplateVersionID: binding.TemplateVersionID, Job: coder.Job{Status: "succeeded"}}
	stop := start
	stop.ID, stop.BuildNumber, stop.Transition, stop.Status = uuid.New(), 7, "stop", "stopped"
	if !stoppedBuildPair([]coder.Build{start, stop}, binding, stop.ID) ||
		!stoppedBuildPair([]coder.Build{stop, start}, binding, stop.ID) {
		t.Fatal("lost matching history")
	}
	for label, change := range map[string]func(*coder.Build){
		"workspace":       func(b *coder.Build) { b.WorkspaceID = uuid.New() },
		"owner":           func(b *coder.Build) { b.WorkspaceOwnerID = uuid.New() },
		"template":        func(b *coder.Build) { b.TemplateVersionID = uuid.New() },
		"different build": func(b *coder.Build) { b.ID = uuid.New() },
		"failure":         func(b *coder.Build) { b.Job.Status = "failed" },
		"transition":      func(b *coder.Build) { b.Transition = "delete" },
		"gap":             func(b *coder.Build) { b.BuildNumber += 2 },
	} {
		for i := 0; i < 2; i++ {
			builds := []coder.Build{start, stop}
			change(&builds[i])
			if stoppedBuildPair(builds, binding, stop.ID) {
				t.Errorf("accepted %s change in row %d", label, i)
			}
		}
	}
	later := start
	later.BuildNumber = 8
	later.ID = uuid.New()
	for _, history := range [][]coder.Build{{}, {start}, {stop}, {start, start, stop}, {stop, stop, start}, {later, stop, start}} {
		if stoppedBuildPair(history, binding, stop.ID) {
			t.Fatal("accepted ambiguous, partial or old history")
		}
	}
}
