package controller

import (
	"context"
	"fmt"

	"lab.example.org/lab-runtime/internal/policy"
)

// A workspace without a live Pod follows one of two protocols. A never
// created reservation has no object UID. An observed one needs an explicit
// terminal report and a separate confirmation from Policy.
func (s *observationScan) observeAbsent(ctx context.Context, inventory *workloadInventory) {
	for _, user := range s.users {
		for _, ws := range user.Workspaces {
			if s.live[ws.ID] || s.blocked[ws.ID] {
				continue
			}
			prev := s.next.Observed[ws.ID]
			if prev.UID != "" && prev.Name != "" && !sameGeneration(prev, ws) {
				// Do not borrow evidence from a different build.
				prev = Observed{}
			}
			if prev.UID == "" || prev.Name == "" {
				s.observeNeverCreated(ctx, inventory, user, ws, prev)
				continue
			}
			if prev.Failed && inventory.hasPod[ws.ID] {
				// The failed Pod is still listed. Its report is already pending.
				s.next.Observed[ws.ID] = prev
				continue
			}
			s.missingSiblings(ws.ID, user, prev, nil)
			prev.Misses++
			s.next.Observed[ws.ID] = prev
			s.missing(ws.ID, user, prev.primaryPod())
		}
	}
}

func (c *Controller) missThreshold() int {
	if c.ReleaseAfterMisses > 0 {
		return c.ReleaseAfterMisses
	}
	return 2
}

func (s *observationScan) observeNeverCreated(ctx context.Context, inventory *workloadInventory,
	user policy.User, ws policy.WorkspaceProjection, prev Observed) {
	if inventory.unknown[user.Namespace] > 0 || inventory.hasPod[ws.ID] || inventory.canCreatePod[ws.ID] {
		delete(s.next.Observed, ws.ID)
		return
	}
	if !sameGeneration(prev, ws) {
		prev = Observed{}
	}
	if prev.NeverCreatedReleased {
		return
	}
	prev.NeverCreated++
	prev.BuildID, prev.ReservationID, prev.SpecRevision = ws.BuildID, ws.ReservationID, ws.SpecRevision
	prev.LastSeen = s.now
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
	threshold := c.missThreshold()
	for wsID, seen := range s.next.Observed {
		if seen.Misses < threshold || seen.UID == "" || seen.Failed {
			continue
		}
		user, ok := s.ownerOf[wsID]
		if !ok {
			continue
		}
		// A vanished Pod is not enough while its controller/job or any
		// unattributable object in the namespace still holds the workload.
		// Those objects can recreate an instance or retain the reservation.
		if !ready[wsID] {
			continue
		}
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
