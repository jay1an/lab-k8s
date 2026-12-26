package controller

import (
	"context"
	"fmt"

	"lab.example.org/lab-runtime/internal/policy"
)

// Both terminal reports and explicit release requests must wait for the
// same consecutive complete, unobstructed scans. Policy can act on either.
func (s *observationScan) observeAbsent(ctx context.Context, inventory *workloadInventory) map[string]bool {
	ready := map[string]bool{}
	for _, user := range s.users {
		for _, ws := range user.Workspaces {
			prev, present := s.next.Observed[ws.ID]
			if s.live[ws.ID] || s.blocked[ws.ID] || inventory.canCreatePod[ws.ID] || inventory.unknown[user.Namespace] > 0 {
				if present {
					prev.Misses, prev.NeverCreated = 0, 0
					s.next.Observed[ws.ID] = prev
				}
				continue
			}
			if !sameGeneration(prev, ws) {
				prev = Observed{}
			}
			if prev.UID == "" || prev.Name == "" {
				if !inventory.hasPod[ws.ID] {
					s.observeNeverCreated(ctx, user, ws, prev)
				}
				continue
			}
			prev.Misses = min(prev.Misses+1, s.controller.missThreshold())
			s.next.Observed[ws.ID] = prev
			if prev.Misses < s.controller.missThreshold() {
				continue
			}
			s.reportTerminal(ws.ID, user, prev)
			// A listed failed Pod is handled by Policy's terminal sweep.
			// Explicit releases additionally need a missing primary UID.
			ready[ws.ID] = len(s.failed[ws.ID]) == 0
		}
	}
	return ready
}

func (c *Controller) missThreshold() int {
	if c.ReleaseAfterMisses > 0 {
		return c.ReleaseAfterMisses
	}
	return 2
}

func (s *observationScan) observeNeverCreated(ctx context.Context, user policy.User, ws policy.WorkspaceProjection, prev Observed) {
	if prev.NeverCreatedReleased {
		return
	}
	prev.NeverCreated = min(prev.NeverCreated+1, s.controller.missThreshold())
	prev.BuildID, prev.ReservationID, prev.SpecRevision = ws.BuildID, ws.ReservationID, ws.SpecRevision
	s.next.Observed[ws.ID] = prev
	c := s.controller
	if prev.NeverCreated < c.missThreshold() || ws.BuildID == "" || ws.ReservationID == "" {
		return
	}
	released, err := c.Policy.ReleaseNeverCreated(ctx, ws.ID, policy.NeverCreatedReleaseRequest{
		WorkspaceID: ws.ID, CoderUserID: user.UserID, Namespace: user.Namespace,
		BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision,
		ScanID: s.id, ListComplete: true, Pods: []string{}, Controllers: []string{},
		Jobs: []string{}, ObservedAt: s.now, Reason: "no_pod_or_controller_in_complete_scans",
	})
	if err != nil {
		// Keep the evidence and retry on a later scan.
		c.mu.Lock()
		c.stats.Errors++
		c.mu.Unlock()
		return
	}
	if released {
		prev.NeverCreatedReleased = true
		s.next.Observed[ws.ID] = prev
		c.mu.Lock()
		c.stats.NeverCreatedReleases++
		c.mu.Unlock()
	}
}

// Release only the exact instance confirmed by Policy. Unconfirmed releases
// keep their UIDs and can be retried in a later complete scan.
func (s *observationScan) releaseConfirmed(ctx context.Context, ready map[string]bool) error {
	c := s.controller
	for wsID, seen := range s.next.Observed {
		if !ready[wsID] {
			continue
		}
		user := s.targets[wsID].owner
		released, err := c.Policy.ReleaseWorkspace(ctx, policy.ReleasedRequest{
			WorkspaceID: wsID, CoderUserID: user.UserID, Namespace: user.Namespace,
			BuildID: seen.BuildID, ReservationID: seen.ReservationID, SpecRevision: seen.SpecRevision,
			ObjectUID: seen.UID, Reason: "stopped", ObservedAt: s.now, ScanID: s.id,
		})
		if err != nil {
			// Keep the evidence and retry on the next scan.
			return fmt.Errorf("release workspace %s: %w", wsID, err)
		}
		if !released {
			// The server did not confirm (another object still exists, or the
			// reservation is already gone). Keep the UID and retry.
			c.mu.Lock()
			c.stats.UnconfirmedReleases++
			c.mu.Unlock()
			continue
		}
		delete(s.next.Observed, wsID)
		c.mu.Lock()
		c.stats.Releases++
		c.mu.Unlock()
	}

	return nil
}

// sameGeneration reports whether cached evidence belongs to the exact trusted
// instance the desired state now names. A legacy cache without identity is not
// proof for a named generation; it must be replaced by fresh scans.
func sameGeneration(prev Observed, ws policy.WorkspaceProjection) bool {
	if ws.BuildID == "" || ws.ReservationID == "" {
		return true
	}
	if prev.BuildID == "" || prev.ReservationID == "" {
		return false
	}
	return prev.BuildID == ws.BuildID && prev.ReservationID == ws.ReservationID &&
		prev.SpecRevision == ws.SpecRevision
}
