package controller

import (
	"context"
	"fmt"
	"slices"
	"strconv"
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/id"
	"lab.example.org/lab-runtime/internal/policy"
)

// An observationScan is local to one reconcile. Only next survives in the
// state store. The same timestamp and ID apply to every observation and
// release from a complete scan, including reports split across batches.
type observationScan struct {
	controller *Controller
	next       *State
	now        time.Time
	id         string
	users      []policy.User
	namespaces map[string]policy.User
	ownerOf    map[string]policy.User

	live     map[string]bool
	blocked  map[string]bool
	terminal []policy.Observation
	reports  []policy.Observation
	skipped  int
}

func (c *Controller) newObservationScan(state policy.DesiredState, next *State) *observationScan {
	s := &observationScan{
		controller: c,
		next:       next,
		now:        c.now(),
		id:         id.New(),
		namespaces: map[string]policy.User{},
		ownerOf:    map[string]policy.User{},
		blocked:    map[string]bool{},
		live:       map[string]bool{},
	}
	for _, user := range state.Users {
		if !c.managesUser(user) {
			continue
		}
		s.users = append(s.users, user)
		s.namespaces[user.Namespace] = user
		for _, ws := range user.Workspaces {
			s.ownerOf[ws.ID] = user
		}
	}
	return s
}

// Recover old identities before listing workloads. An incomplete list must
// never advance missing counters or publish evidence of a stopped workspace.
func (c *Controller) observe(ctx context.Context, state policy.DesiredState, next *State) error {
	scan := c.newObservationScan(state, next)
	scan.recoverIdentities(ctx)
	inventory, err := c.listWorkloads(ctx, scan.namespaces)
	if err != nil {
		return err
	}

	scan.collectPods(inventory.pods)
	scan.observeAbsent(ctx, inventory)
	ready := scan.allowTerminalReports(inventory)
	if err := scan.report(ctx); err != nil {
		return err
	}
	if err := scan.releaseConfirmed(ctx, ready); err != nil {
		return err
	}

	c.syncHomeGrace(ctx, scan.namespaces, inventory.gracePods, inventory.trainingPlans)
	return nil
}

// The persistent state may predate multi-Pod tracking. Merge identities
// known to Policy only for a matching build, reservation and revision.
func (s *observationScan) recoverIdentities(ctx context.Context) {
	for _, user := range s.users {
		for _, ws := range user.Workspaces {
			prev := s.next.Observed[ws.ID]
			if prev.UID == "" && len(prev.Objects) == 0 {
				continue
			}
			if ws.BuildID == "" || ws.ReservationID == "" || ws.SpecRevision < 1 {
				s.blocked[ws.ID] = true
				continue
			}
			active, err := s.controller.Policy.ActivePods(ctx, policy.ActivePodsRequest{
				WorkspaceID: ws.ID, OwnerID: user.UserID, Namespace: user.Namespace,
				BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision})
			if err != nil || active.WorkspaceID != ws.ID || active.BuildID != ws.BuildID ||
				active.ReservationID != ws.ReservationID || active.SpecRevision != ws.SpecRevision ||
				active.Namespace != user.Namespace {
				s.blocked[ws.ID] = true
				continue
			}
			if prev.Objects == nil {
				prev.Objects = map[string]ObservedObject{}
			}
			for _, pod := range active.Pods {
				if pod.Name == "" || pod.UID == "" {
					s.blocked[ws.ID] = true
					break
				}
				prev.Objects[pod.UID] = ObservedObject{UID: pod.UID, Name: pod.Name,
					BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision,
					LastSeen: s.now}
			}
			s.next.Observed[ws.ID] = prev
		}
	}
}

// A failed Pod or a missing Pod can lead Policy to expire a reservation.
// Filter those reports only after checking all objects in this scan.
func (s *observationScan) allowTerminalReports(inventory *workloadInventory) map[string]bool {
	ready := map[string]bool{}
	for _, user := range s.users {
		for _, ws := range user.Workspaces {
			ready[ws.ID] = !s.blocked[ws.ID] && !s.live[ws.ID] &&
				!inventory.canCreatePod[ws.ID] && inventory.unknown[user.Namespace] == 0
		}
	}
	for _, row := range s.terminal {
		if ready[row.WorkspaceID] {
			s.reports = append(s.reports, row)
		}
	}
	return ready
}

func (s *observationScan) report(ctx context.Context) error {
	c := s.controller
	c.mu.Lock()
	c.stats.SkippedPods += int64(s.skipped)
	c.mu.Unlock()
	if len(s.reports) == 0 {
		return nil
	}
	for batch := range slices.Chunk(s.reports, 500) {
		ack, err := c.Policy.ReportObservations(ctx, batch)
		if err != nil {
			return fmt.Errorf("report observations: %w", err)
		}
		if len(ack.Rejected) != 0 || ack.Accepted != len(batch) {
			return fmt.Errorf("policy accepted %d of %d observations%s; no release attempted",
				ack.Accepted, len(batch), rejectionSummary(ack.Rejected))
		}
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	c.stats.Observations += int64(len(s.reports))
	for _, seen := range s.next.Observed {
		if seen.UID == "" && seen.NeverCreated > 0 {
			c.stats.NeverCreatedCandidates++
		}
	}
	return nil
}

// rejectionSummary keeps the backend's bounded workspace id/reason so an
// accepted/rejected mismatch is diagnosable without dumping requests or tokens.
func rejectionSummary(rejected []struct {
	WorkspaceID string `json:"workspace_id"`
	Reason      string `json:"reason"`
}) string {
	if len(rejected) == 0 {
		return ""
	}
	const limit = 5
	parts := make([]string, 0, limit)
	for i, item := range rejected {
		if i == limit {
			break
		}
		id, reason := item.WorkspaceID, item.Reason
		if len(id) > 80 {
			id = id[:80]
		}
		if len(reason) > 120 {
			reason = reason[:120]
		}
		parts = append(parts, id+":"+reason)
	}
	return " (rejected " + strconv.Itoa(len(rejected)) + ": " + strings.Join(parts, "; ") + ")"
}
