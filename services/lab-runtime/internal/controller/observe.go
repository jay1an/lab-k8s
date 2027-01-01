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
	"lab.example.org/lab-runtime/internal/project"
)

type workspaceTarget struct {
	owner    policy.User
	instance identity
}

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
	targets    map[string]workspaceTarget

	live    map[string]bool
	blocked map[string]bool
	failed  map[string][]policy.Observation
	reports []policy.Observation
	skipped int
}

func (c *Controller) newObservationScan(state policy.DesiredState, next *State) *observationScan {
	s := &observationScan{
		controller: c,
		next:       next,
		now:        c.now(),
		id:         id.New(),
		namespaces: map[string]policy.User{},
		targets:    map[string]workspaceTarget{},
		blocked:    map[string]bool{},
		live:       map[string]bool{},
		failed:     map[string][]policy.Observation{},
	}
	for _, user := range state.Users {
		if !c.managesUser(user) {
			// A scope change does not mean these workspaces were retired.
			for _, ws := range user.Workspaces {
				s.blocked[ws.ID] = true
			}
			continue
		}
		s.users = append(s.users, user)
		s.namespaces[user.Namespace] = user
		for _, ws := range user.Workspaces {
			s.targets[ws.ID] = workspaceTarget{owner: user, instance: identity{BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision}}
		}
	}
	return s
}

// An incomplete list must never discard cached identities, advance
// missing counters or publish evidence of a stopped workspace.
func (c *Controller) observe(ctx context.Context, state policy.DesiredState, next *State) error {
	scan := c.newObservationScan(state, next)
	// Drop the shortcut on any failure. Never carry the last successful
	// timestamp across a partial scan or renew it on a heartbeat.
	previous := c.lastInventory
	c.lastInventory = nil
	pods, err := c.listWorkloadObjects(ctx, project.PodResource)
	if err != nil {
		return err
	}
	current := scan.stamp(pods)
	if previous.matches(current) {
		// Build only positive reports in a private copy. This path cannot
		// advance missing counters, retire identities, or authorize writes.
		scratch := next.clone()
		pulse := c.newObservationScan(state, &scratch)
		if pulse.runningOnly(pods, *next) {
			if err = pulse.report(ctx); err != nil {
				return err
			}
			c.lastInventory = previous
			c.mu.Lock()
			c.stats.PodHeartbeats++
			c.mu.Unlock()
			return nil
		}
	}
	inventory, err := c.completeInventory(ctx, scan.namespaces, pods)
	if err != nil {
		return err
	}

	scan.recoverIdentities(ctx)
	scan.collectPods(inventory.pods)
	ready := scan.observeAbsent(ctx, inventory)
	if err := scan.report(ctx); err != nil {
		return err
	}
	if err := scan.releaseConfirmed(ctx, ready); err != nil {
		return err
	}

	scan.retireCheckpoints(inventory)
	c.syncHomeGrace(ctx, scan.namespaces, inventory.gracePods, inventory.trainingPlans)
	c.lastInventory = scan.confirmed(current)
	c.mu.Lock()
	c.stats.FullInventories++
	c.mu.Unlock()
	return nil
}

// Retire local memory only after both Policy and Kubernetes have let go.
// Older checkpoints lack a namespace, so any unattributed workload keeps
// all of them. This never requests a release or changes a workload.
func (s *observationScan) retireCheckpoints(inventory *workloadInventory) {
	if len(s.users) == 0 {
		return
	}
	for _, unknown := range inventory.unknown {
		if unknown > 0 {
			return
		}
	}
	for wsID := range s.next.Observed {
		if _, wanted := s.targets[wsID]; !wanted && !s.blocked[wsID] && !inventory.hasPod[wsID] && !inventory.canCreatePod[wsID] {
			delete(s.next.Observed, wsID)
		}
	}
}

// The persistent state may predate multi-Pod tracking. Merge identities
// known to Policy only for a matching build, reservation and revision.
func (s *observationScan) recoverIdentities(ctx context.Context) {
	for _, user := range s.users {
		for _, ws := range user.Workspaces {
			prev := s.next.Observed[ws.ID]
			if !sameGeneration(prev, ws) {
				prev = Observed{}
				delete(s.next.Observed, ws.ID)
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
			if len(active.Pods) == 0 && len(active.SucceededPods) == 0 {
				continue
			}
			for i, pod := range slices.Concat(active.Pods, active.SucceededPods) {
				valid := pod.State == "running" || pod.State == "pending" || pod.State == "unknown"
				if i >= len(active.Pods) {
					valid = pod.State == "succeeded"
				}
				if pod.Name == "" || pod.UID == "" || !valid {
					s.blocked[ws.ID] = true
					break
				}
				prev.track(ObservedObject{UID: pod.UID, Name: pod.Name,
					BuildID: ws.BuildID, ReservationID: ws.ReservationID, SpecRevision: ws.SpecRevision}, false)
			}
			s.next.Observed[ws.ID] = prev
		}
	}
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
