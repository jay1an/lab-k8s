package controller

import (
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Collect all active UIDs first. A rolling replacement may show two Pods
// for the same reservation, and either Pod may appear first in a LIST.
func (s *observationScan) collectPods(pods []map[string]any) {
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
		// A terminating previous generation blocks an absence decision
		// without poisoning the report batch for unrelated workspaces.
		target, wanted := s.targets[workspaceID]
		if !ok || uid == "" || podName == "" || !wanted || target.owner.Namespace != namespace || target.instance != identity {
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
			s.failed[workspaceID] = append(s.failed[workspaceID], observation)
		} else {
			// A succeeded Pod can still be listed. Keep its UID until an
			// actual absence, including if it finished before our first scan.
			s.reports = append(s.reports, observation)
			s.live[workspaceID] = true
		}
		s.rememberPod(observation)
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
	// Upgrade a cache that only held a primary UID.
	if prev.UID != "" && prev.UID != pod.UID {
		if _, exists := prev.Objects[prev.UID]; !exists {
			prev.Objects[prev.UID] = prev.primaryPod()
		}
	}
	// Policy has one row per Pod name. A replacement with the same
	// name supersedes the old UID, including in recovered state.
	for uid, previous := range prev.Objects {
		if previous.Name == pod.Name && uid != pod.UID {
			delete(prev.Objects, uid)
		}
	}
	prev.NeverCreated, prev.NeverCreatedReleased = 0, false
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

// Policy may reclaim on terminal reports even if the separate release
// request never arrives. Only publish after the complete-scan threshold.
// Keep the primary last, so an interrupted batch cannot hide a live sibling.
func (s *observationScan) reportTerminal(wsID string, user policy.User, prev Observed) {
	failed := s.failed[wsID]
	reported := make(map[string]bool, len(prev.Objects))
	for _, row := range failed {
		s.reports = append(s.reports, row)
		reported[row.Name] = true
	}
	for _, object := range prev.Objects {
		if object.Name == prev.Name || reported[object.Name] {
			continue
		}
		s.missing(wsID, user, object)
		reported[object.Name] = true
	}
	if !reported[prev.Name] {
		s.missing(wsID, user, prev.primaryPod())
	}
}

func (s *observationScan) missing(wsID string, user policy.User, object ObservedObject) {
	s.reports = append(s.reports, policy.Observation{
		WorkspaceID: wsID, CoderUserID: user.UserID, Namespace: user.Namespace,
		BuildID: object.BuildID, ReservationID: object.ReservationID, SpecRevision: object.SpecRevision,
		Kind: "pod", Name: object.Name, UID: object.UID, State: "missing",
		ObservedAt: s.now, Source: "kubernetes", ScanID: s.id, ListComplete: true,
	})
}
