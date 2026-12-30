package httpapi

import (
	"context"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/store"
)

// ReconcileCreditStops runs on the existing maintenance tick, outside the
// release path. Repeated lookups never modify a confirmed cutoff. When
// history is unavailable the ledger keeps only observed usage for review.
func (s *Server) ReconcileCreditStops(parent context.Context) error {
	ctx, cancel := context.WithTimeout(parent, 8*time.Second)
	defer cancel()
	if _, err := s.Store.ReconcileCreditRuns(ctx); err != nil {
		return err
	}
	reader, ok := s.Workspaces.(WorkspaceBuildHistoryReader)
	if !ok {
		return nil
	}
	runs, err := s.Store.PendingCreditStops(ctx)
	if err != nil {
		return err
	}
	for _, run := range runs {
		request, done := context.WithTimeout(ctx, 2*time.Second)
		builds, lookupErr := reader.WorkspaceBuildHistoryOwn(request, run.Owner, run.Workspace)
		done()
		var at *time.Time
		if lookupErr == nil {
			at = stopForRun(run, builds)
		}
		if err := s.Store.RecordCreditStop(ctx, run, at); err != nil {
			return err
		}
	}
	return nil
}

// The user may have restarted before the previous release was recorded.
// A latest-build guess would then charge one execution for another.
func stopForRun(run store.StopCandidate, history []coder.Build) *time.Time {
	byNumber := make(map[int]coder.Build, len(history))
	index := 0
	for _, b := range history {
		if b.WorkspaceID != run.Workspace || b.WorkspaceOwnerID != run.Owner || b.BuildNumber <= 0 {
			return nil
		}
		if _, dup := byNumber[b.BuildNumber]; dup {
			return nil
		}
		byNumber[b.BuildNumber] = b
		if b.ID == run.Build {
			if index != 0 || b.Transition != "start" || b.Job.Status != "succeeded" {
				return nil
			}
			index = b.BuildNumber
		}
	}
	if index == 0 {
		return nil
	}
	stop := byNumber[index+1]
	if stop.ID == uuid.Nil || stop.ID == run.Build || stop.Job.Status != "succeeded" ||
		!((stop.Transition == "stop" && stop.Status == "stopped") || (stop.Transition == "delete" && stop.Status == "deleted")) ||
		stop.CreatedAt.Before(run.Opened) || stop.CreatedAt.After(run.Closed) {
		return nil
	}
	return &stop.CreatedAt
}
