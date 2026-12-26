package offboard

import (
	"context"
	"fmt"
	"sort"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

type offboardTarget struct {
	WorkspaceID string
	BuildID     string
	PodNames    []string
	PodUIDs     []string
}

func podClaimNames(pod map[string]any) []string {
	var out []string
	volumes, _ := nestedMap(pod, "spec")["volumes"].([]any)
	for _, raw := range volumes {
		volume, _ := raw.(map[string]any)
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		if claim := stringValue(pvc["claimName"]); claim != "" {
			out = append(out, claim)
		}
	}
	return out
}

func hasClaim(pod map[string]any, claim string) bool {
	for _, name := range podClaimNames(pod) {
		if name == claim {
			return true
		}
	}
	return false
}

func (e *Executor) classifyPods(pods []map[string]any, user policy.User, ex *policy.ExchangeProjection) ([]offboardTarget, []string, []string, []string) {
	targets := map[string]*offboardTarget{}
	var dav, bootstrap, unknown []string
	for _, pod := range pods {
		if !hasClaim(pod, ex.Claim) {
			continue
		}
		meta := nestedMap(pod, "metadata")
		name := stringValue(meta["name"])
		namespace := stringValue(meta["namespace"])
		labels := stringMap(meta["labels"])
		app := labels[project.DAVAppLabel]
		if app == project.DAVAppValue {
			dav = append(dav, namespace+"/"+name)
			continue
		}
		if app == project.ExchangeBootstrapAppValue {
			bootstrap = append(bootstrap, namespace+"/"+name)
			continue
		}
		owner := labels[project.OwnerIDLabel]
		workspaceID := labels[project.WorkspaceIDLabel]
		buildID := labels["lab.example/build-id"]
		if owner != e.OwnerID || owner != user.UserID || namespace != user.Namespace ||
			!uuidPattern.MatchString(workspaceID) || !uuidPattern.MatchString(buildID) {
			unknown = append(unknown, namespace+"/"+name)
			continue
		}
		key := workspaceKey(workspaceID, buildID)
		target := targets[key]
		if target == nil {
			target = &offboardTarget{WorkspaceID: workspaceID, BuildID: buildID}
			targets[key] = target
		}
		target.PodNames = append(target.PodNames, name)
		target.PodUIDs = append(target.PodUIDs, stringValue(meta["uid"]))
	}
	out := make([]offboardTarget, 0, len(targets))
	for _, target := range targets {
		sort.Strings(target.PodNames)
		sort.Strings(target.PodUIDs)
		out = append(out, *target)
	}
	sort.Strings(dav)
	sort.Strings(bootstrap)
	sort.Strings(unknown)
	return out, dav, bootstrap, unknown
}
func (e *Executor) processWorkspaces(ctx context.Context, state *State, user policy.User, now time.Time) error {
	ex := user.Exchange
	pods, err := e.Kube.ListObjects(ctx, project.PodResource, user.Namespace, "")
	if err != nil {
		return fmt.Errorf("list exchange namespace pods: %w", err)
	}
	targets, dav, bootstrap, unknown := e.classifyPods(pods, user, ex)
	state.DAVLeftovers = dav
	state.BootstrapLeftovers = bootstrap
	state.UnknownLeftovers = unknown
	// Verify previously observed stopping states that no longer have a Pod.
	targetKeys := map[string]bool{}
	for _, target := range targets {
		targetKeys[workspaceKey(target.WorkspaceID, target.BuildID)] = true
	}
	for key, ws := range state.Workspaces {
		if targetKeys[key] {
			continue
		}
		if ws.State != StateStopped {
			e.reconcileAbsent(ctx, state, ws, now)
		}
	}
	sort.Slice(targets, func(i, j int) bool {
		if targets[i].WorkspaceID != targets[j].WorkspaceID {
			return targets[i].WorkspaceID < targets[j].WorkspaceID
		}
		return targets[i].BuildID < targets[j].BuildID
	})
	for _, target := range targets {
		if err := e.processTarget(ctx, state, target, now, ex); err != nil {
			return err
		}
	}
	return nil
}
