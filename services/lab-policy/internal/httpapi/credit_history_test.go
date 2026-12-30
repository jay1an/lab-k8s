package httpapi

import (
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/store"
)

func TestCreditStopMatchesBuildNotLatest(t *testing.T) {
	at := time.Now()
	r := store.StopCandidate{Owner: uuid.New(), Workspace: uuid.New(), Build: uuid.New(), Opened: at.Add(-time.Minute), Closed: at.Add(time.Minute)}
	start := coder.Build{ID: r.Build, BuildNumber: 3, Transition: "start", WorkspaceID: r.Workspace, WorkspaceOwnerID: r.Owner}
	start.Job.Status = "succeeded"
	stop := start
	stop.ID, stop.Transition, stop.Status, stop.BuildNumber, stop.CreatedAt = uuid.New(), "stop", "stopped", 4, at
	next := start
	next.ID, next.BuildNumber = uuid.New(), 5
	if got := stopForRun(r, []coder.Build{next, stop, start}); got == nil || !got.Equal(at) {
		t.Fatal("historical pair missed")
	}
	for _, change := range []func(*coder.Build){
		func(s *coder.Build) { s.WorkspaceOwnerID = uuid.New() }, func(s *coder.Build) { s.WorkspaceID = uuid.New() },
		func(s *coder.Build) { s.CreatedAt = at.Add(time.Hour) }, func(s *coder.Build) { s.BuildNumber = 3 },
		func(s *coder.Build) { s.ID = r.Build }, func(s *coder.Build) { s.Job.Status = "failed" },
	} {
		bad := stop
		change(&bad)
		if stopForRun(r, []coder.Build{bad, start}) != nil {
			t.Fatal("wrong stop accepted")
		}
	}
}
