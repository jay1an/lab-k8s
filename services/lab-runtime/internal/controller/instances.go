package controller

import (
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Collect all active UIDs first. A rolling replacement may show two Pods
// for the same reservation, and either Pod may appear first in a LIST.
func (s *observationScan) collectPods(pods []map[string]any) {
	livePods := map[string]bool{}
	s.reports = make([]policy.Observation, 0, len(pods))
	for _, pod := range pods {
		meta := nestedMap(pod, "metadata")
		namespace, _ := meta["namespace"].(string)
		user, managed := s.namespaces[namespace]
		if !managed {
			continue
		}
		labels := nestedMap(meta, "labels")
		workspaceID, _ := labels[project.WorkspaceIDLabel].(string)
		if workspaceID == "" {
			continue
		}
		identity, ok := identityFromLabels(labels)
		uid, _ := meta["uid"].(string)
		podName, _ := meta["name"].(string)
		if !ok || uid == "" || podName == "" {
			s.skipped++
			s.blocked[workspaceID] = true
			continue
		}
		totals, complete := podUsage(pod)
		if !complete {
			// This workspace was seen. Neither zero usage nor disappearance
			// is supported by the evidence; other workspaces can proceed.
			s.skipped++
			s.blocked[workspaceID] = true
			continue
		}
		stateName := podState(pod)
		observation := policy.Observation{
			WorkspaceID: workspaceID, CoderUserID: user.UserID, Namespace: namespace,
			BuildID: identity.BuildID, ReservationID: identity.ReservationID, SpecRevision: identity.SpecRevision,
			Kind: "pod", Name: podName, UID: uid, State: stateName,
			CPU: totals.Requests.CPU, Memory: totals.Requests.Memory, GPUStandard: totals.GPUCount(),
			ObservedAt: s.now, Source: "kubernetes", ScanID: s.id, ListComplete: true,
		}

		if stateName == "failed" {
			s.terminal = append(s.terminal, observation)
		} else {
			s.reports = append(s.reports, observation)
			if stateName == "succeeded" {
				continue
			}
			s.live[workspaceID] = true
			livePods[uid] = true
		}
		s.rememberPod(observation)
	}
	for wsID, prev := range s.next.Observed {
		if s.live[wsID] && !s.blocked[wsID] {
			s.missingSiblings(wsID, s.ownerOf[wsID], prev, livePods)
		}
	}
}

func (s *observationScan) rememberPod(pod policy.Observation) {
	prev := s.next.Observed[pod.WorkspaceID]
	if prev.UID != "" && (prev.BuildID != pod.BuildID ||
		prev.ReservationID != pod.ReservationID || prev.SpecRevision != pod.SpecRevision) {
		prev = Observed{}
	}
	if prev.Objects == nil {
		prev.Objects = map[string]ObservedObject{}
	}
	if pod.State == "failed" {
		// A failed Pod is terminal only after the whole workspace is clear.
		prev.Failed = true
	} else {
		prev.Misses = 0
		// A legacy record may have only a primary UID. Keep the old Pod
		// known when a new live Pod replaces it.
		if prev.UID != "" && prev.UID != pod.UID {
			if _, exists := prev.Objects[prev.UID]; !exists {
				prev.Objects[prev.UID] = prev.primaryPod()
			}
		}
	}
	prev.UID, prev.Name = pod.UID, pod.Name
	prev.BuildID, prev.ReservationID, prev.SpecRevision = pod.BuildID, pod.ReservationID, pod.SpecRevision
	prev.LastSeen = s.now
	prev.Objects[pod.UID] = prev.primaryPod()
	s.next.Observed[pod.WorkspaceID] = prev
}

func (prev Observed) primaryPod() ObservedObject {
	return ObservedObject{UID: prev.UID, Name: prev.Name, BuildID: prev.BuildID, ReservationID: prev.ReservationID,
		SpecRevision: prev.SpecRevision, LastSeen: prev.LastSeen}
}

// A disappeared sibling must eventually be retired by UID. The primary
// Pod has separate workspace-level miss counts and release handling.
func (s *observationScan) missingSiblings(wsID string, user policy.User, prev Observed, livePods map[string]bool) {
	for uid, object := range prev.Objects {
		if uid == prev.UID || livePods[uid] {
			continue
		}
		object.Misses++
		prev.Objects[uid] = object
		s.missing(wsID, user, object)
	}
}

func (s *observationScan) missing(wsID string, user policy.User, object ObservedObject) {
	s.terminal = append(s.terminal, policy.Observation{
		WorkspaceID: wsID, CoderUserID: user.UserID, Namespace: user.Namespace,
		BuildID: object.BuildID, ReservationID: object.ReservationID, SpecRevision: object.SpecRevision,
		Kind: "pod", Name: object.Name, UID: object.UID, State: "missing",
		ObservedAt: s.now, Source: "kubernetes", ScanID: s.id, ListComplete: true,
	})
}
