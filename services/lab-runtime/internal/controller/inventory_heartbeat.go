package controller

import (
	"maps"
	"reflect"
	"time"

	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/training"
)

// A recent full scan may avoid producer lists only for a positive heartbeat.
// This is volatile evidence of sameness, never a cache of Pod contents. A
// failed read, replacement or missed heartbeat must not extend it.
const fullInventoryInterval = 30 * time.Second

type namespaceStamp struct {
	owner, status, volume string
	revision              int64
	graceEligible         bool
}

type inventoryStamp struct {
	at    time.Time
	users map[string]namespaceStamp
	pods  map[kube.NamespacedName]kube.ObjectVersion
}

func (s *observationScan) stamp(pods []map[string]any) *inventoryStamp {
	sample := &inventoryStamp{at: s.now, users: map[string]namespaceStamp{}, pods: map[kube.NamespacedName]kube.ObjectVersion{}}
	for ns, user := range s.namespaces {
		sample.users[ns] = namespaceStamp{
			owner: user.UserID, status: user.Status, revision: user.Revision,
			volume: user.Home.Volume, graceEligible: homegrace.Eligible(user),
		}
	}
	for _, pod := range pods {
		meta := nestedMap(pod, "metadata")
		ns := stringValue(meta["namespace"])
		if _, managed := s.namespaces[ns]; !managed {
			continue
		}
		key := kube.NamespacedName{Namespace: ns, Name: stringValue(meta["name"])}
		version := kube.VersionAt(pod, key)
		// Training Pods need current Job identities for disk grace and
		// accounting. A deleting Pod has no stable version either.
		if !version.Valid() || sample.pods[key].Valid() || training.IsTask(pod) {
			return nil
		}
		sample.pods[key] = version
	}
	return sample
}

// A partial Policy response is also a reason to recheck producer lists.
// Workspaces outside this controller's scope are intentionally blocked.
func (s *observationScan) confirmed(sample *inventoryStamp) *inventoryStamp {
	for id := range s.targets {
		if s.blocked[id] {
			return nil
		}
	}
	return sample
}

func (prior *inventoryStamp) matches(current *inventoryStamp) bool {
	return prior != nil && current != nil && !current.at.Before(prior.at) && current.at.Sub(prior.at) < fullInventoryInterval &&
		maps.Equal(prior.users, current.users) && maps.Equal(prior.pods, current.pods)
}

// Use the ordinary Pod parser for identity, resources and GPU measurements.
// Require exactly one running Pod per desired workspace. Empty sets are safe
// only with no durable checkpoints left to retire. A rolling replacement or
// an unconfirmed generation must take the normal full-inventory path.
func (s *observationScan) runningOnly(pods []map[string]any, previous State) bool {
	if len(previous.Observed) != len(s.targets) {
		return false
	}
	s.collectPods(pods)
	if s.skipped != 0 || len(s.failed) != 0 || len(s.live) != len(s.targets) || len(s.reports) != len(s.targets) {
		return false
	}
	for _, o := range s.reports {
		old := previous.Observed[o.WorkspaceID]
		if o.State != "running" || old.Misses != 0 || old.NeverCreated != 0 || old.NeverCreatedReleased || len(old.Objects) > 1 {
			return false
		}
	}
	return reflect.DeepEqual(s.next.Observed, previous.Observed)
}
