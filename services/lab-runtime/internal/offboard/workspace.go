package offboard

import (
	"context"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/expiry"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func (e *Executor) setWorkspace(state *State, ws WorkspaceState, now time.Time) {
	if state.Workspaces == nil {
		state.Workspaces = map[string]WorkspaceState{}
	}
	ws.UpdatedAt = now
	state.Workspaces[workspaceKey(ws.WorkspaceID, ws.BuildID)] = ws
}

func (e *Executor) processTarget(ctx context.Context, state *State, target offboardTarget, now time.Time, ex *policy.ExchangeProjection) error {
	key := workspaceKey(target.WorkspaceID, target.BuildID)
	ws, ok := state.Workspaces[key]
	if !ok {
		ws = WorkspaceState{WorkspaceID: target.WorkspaceID, BuildID: target.BuildID}
	}
	if ws.NextAttempt.After(now) {
		return nil
	}

	// A recorded stop can be newer than the still-visible Coder build.
	// Re-read it, including after restart. A completed workspace mounted
	// again by a new Pod must still pass through normal stop eligibility.
	if ws.StopBuildID != "" && ws.State != StateStopped {
		e.verifyAfterStop(ctx, state, ws, target, now)
		return nil
	}
	ws.StopBuildID = ""
	workspace, err := e.Coder.Workspace(ctx, target.WorkspaceID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("read Coder workspace: %w", err))
		e.setWorkspace(state, ws, now)
		return nil
	}
	if workspace.ID != "" && workspace.ID != target.WorkspaceID {
		e.blockWorkspace(&ws, now, "Coder workspace ID does not match the Pod")
		e.setWorkspace(state, ws, now)
		return nil
	}
	if workspace.OwnerID != e.OwnerID {
		e.blockWorkspace(&ws, now, "Coder workspace owner does not match the offboard owner")
		e.setWorkspace(state, ws, now)
		return nil
	}
	if workspace.LatestBuild == nil || workspace.LatestBuild.ID != target.BuildID {
		e.blockWorkspace(&ws, now, "workspace latest build is not the mounting Pod build")
		e.setWorkspace(state, ws, now)
		return nil
	}
	ws.PodUIDs = target.PodUIDs
	switch workspace.LatestBuild.Status {
	case "stopped":
		ws.State = StateBlocked
		ws.LastError = "old workspace Pod still mounts the revoked exchange claim after stopped"
		ws.NextAttempt = e.backoff(ws.Attempt+1, now)
		e.setWorkspace(state, ws, now)
		return nil
	case "stopping":
		ws.State = StateStopping
		ws.LastError = "workspace stop is in progress"
		ws.NextAttempt = e.backoff(ws.Attempt+1, now)
		e.setWorkspace(state, ws, now)
		return nil
	case "failed", "deleted":
		ws.State = StateBlocked
		ws.LastError = "workspace build is " + workspace.LatestBuild.Status + " but its Pod still mounts the claim"
		e.setWorkspace(state, ws, now)
		return nil
	case "running", "starting", "pending", "":
		// stop eligible
	default:
		e.blockWorkspace(&ws, now, "unknown Coder build status "+workspace.LatestBuild.Status)
		e.setWorkspace(state, ws, now)
		return nil
	}
	if err := e.confirmWrite(ctx, state, ex, false); err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("pre-write recheck failed: %w", err))
		e.setWorkspace(state, ws, now)
		return nil
	}
	writeCtx, cancel := e.writeContext(ctx, state)
	stopBuild, err := e.Coder.Stop(writeCtx, expiry.StopTarget{
		OwnerID: e.OwnerID, WorkspaceID: target.WorkspaceID, BuildID: target.BuildID,
	})
	cancel()
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("submit Coder stop: %w", err))
		e.setWorkspace(state, ws, now)
		return nil
	}
	ws.State = StateStopping
	ws.StopBuildID = stopBuild
	ws.LastError = ""
	ws.UpdatedAt = now
	e.setWorkspace(state, ws, now)
	// Persist the fact that Coder accepted a stop before the readback; a
	// restart can then continue verification without inventing a new action.
	if err := e.Store.Save(ctx, *state); err != nil {
		// Preserve the accepted stop ID for the final save. Do not submit
		// another stop if the durable checkpoint failed.
		return fmt.Errorf("record accepted stop: %w", err)
	}
	e.verifyAfterStop(ctx, state, ws, target, now)
	return nil
}

func (e *Executor) verifyAfterStop(ctx context.Context, state *State, ws WorkspaceState, target offboardTarget, now time.Time) {
	ws.PodUIDs = target.PodUIDs
	workspace, err := e.Coder.Workspace(ctx, target.WorkspaceID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("read Coder workspace after stop: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	if (workspace.ID != "" && workspace.ID != ws.WorkspaceID) || workspace.OwnerID != e.OwnerID || workspace.LatestBuild == nil ||
		(workspace.LatestBuild.ID != target.BuildID && workspace.LatestBuild.ID != ws.StopBuildID) {
		e.blockWorkspace(&ws, now, "workspace identity changed during stop")
		e.setWorkspace(state, ws, now)
		return
	}
	pods, err := e.Kube.ListObjects(ctx, project.PodResource, userNamespaceFor(e.OwnerID), "")
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("list Pods after stop: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	stillMounted := false
	for _, pod := range pods {
		if !hasClaim(pod, "exchange-"+e.StorageID) {
			continue
		}
		meta := nestedMap(pod, "metadata")
		labels := stringMap(meta["labels"])
		if labels[project.OwnerIDLabel] == e.OwnerID &&
			labels[project.WorkspaceIDLabel] == target.WorkspaceID &&
			labels["lab.example/build-id"] == target.BuildID {
			stillMounted = true
			break
		}
	}
	if workspace.LatestBuild.Status == "stopped" && !stillMounted {
		ws.State = StateStopped
		ws.Attempt = 0
		ws.NextAttempt = time.Time{}
		ws.LastError = ""
		ws.UpdatedAt = now
		e.setWorkspace(state, ws, now)
		return
	}
	ws.State = StateStopping
	ws.Attempt++
	ws.NextAttempt = e.backoff(ws.Attempt, now)
	if stillMounted {
		ws.LastError = "old workspace Pod is still mounted after stop"
	} else {
		ws.LastError = "Coder build is not stopped yet"
	}
	e.setWorkspace(state, ws, now)
}

func (e *Executor) reconcileAbsent(ctx context.Context, state *State, ws WorkspaceState, now time.Time) {
	workspace, err := e.Coder.Workspace(ctx, ws.WorkspaceID)
	if err != nil {
		e.failWorkspace(&ws, now, fmt.Errorf("read workspace for absent Pod: %w", err))
		e.setWorkspace(state, ws, now)
		return
	}
	if (workspace.ID != "" && workspace.ID != ws.WorkspaceID) || workspace.OwnerID != e.OwnerID || workspace.LatestBuild == nil ||
		(workspace.LatestBuild.ID != ws.BuildID && workspace.LatestBuild.ID != ws.StopBuildID) {
		e.blockWorkspace(&ws, now, "workspace build changed while waiting for old Pods to disappear")
		e.setWorkspace(state, ws, now)
		return
	}
	if workspace.LatestBuild.Status == "stopped" {
		ws.State = StateStopped
		ws.Attempt = 0
		ws.NextAttempt = time.Time{}
		ws.LastError = ""
		e.setWorkspace(state, ws, now)
		return
	}
	e.blockWorkspace(&ws, now, "old Pod is absent but Coder build is still "+workspace.LatestBuild.Status)
	e.setWorkspace(state, ws, now)
}

func (e *Executor) failWorkspace(ws *WorkspaceState, now time.Time, err error) {
	ws.State = StateFailed
	ws.Attempt++
	ws.NextAttempt = e.backoff(ws.Attempt, now)
	ws.LastError = err.Error()
}

func (e *Executor) blockWorkspace(ws *WorkspaceState, now time.Time, msg string) {
	ws.State = StateBlocked
	ws.LastError = msg
	ws.UpdatedAt = now
}

func userNamespaceFor(owner string) string { return "coder-u-" + owner }
