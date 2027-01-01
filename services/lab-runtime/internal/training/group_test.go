package training

import (
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.internal/training-hardware"
)

const peerJob = "01922e45-581b-47cf-9455-5432a21d8431"

func pairPlan() Plan {
	p := ddpPlan()
	*p.Spec.GPUCount = 4
	p.Spec.NodeCount, p.Spec.CPU, p.Spec.MemoryGiB = 2, 2, 4
	p.Placement.Peer = &hardware.TrainingPeer{Node: "lab-t4-02", ObservedAt: time.Now()}
	p.Pair = &policy.TrainingPair{}
	return p
}

func TestPairContracts(t *testing.T) {
	p := pairPlan()
	if !Valid(p) {
		t.Fatal("valid group")
	}
	if _, err := Build(forRank(p, 1), true); err == nil {
		t.Fatal("worker released before coordinator")
	}
	a := fixturePod(p)
	p.PodUID = testPod
	p.Placement.Confirmed = true
	p.Pair.JobUID = peerJob
	p.Pair.LeaderIP = "172.20.1.31"
	b := fixturePod(forRank(p, 1))
	metadata(b)["uid"] = "57eaa875-148c-4616-91aa-274161a174e9"
	for rank, pod := range []obj{a, b} {
		local := ForObject(p, pod)
		spec := field(pod, "spec")
		if local.NodeRank != rank || !ManagedPod(pod, p.Owner) {
			t.Fatal("unknown member", rank)
		}
		host := []string{"lab-t4-01", "lab-t4-02"}[rank]
		spec["nodeName"] = host
		if err := MatchPod(local, pod, true); err != nil {
			t.Fatal(err)
		}
		container := spec["containers"].([]any)[0].(obj)
		resources := field(field(container, "resources"), "limits")
		if field(spec, "nodeSelector")["kubernetes.io/hostname"] != host || resources["nvidia.com/gpu"] != "2" ||
			resources["cpu"] != "1" || resources["memory"] != "2Gi" || spec["dnsPolicy"] != "None" {
			t.Fatal("wrong split or selector")
		}
		spec["nodeName"] = "other-node"
		if MatchPod(local, pod, true) == nil {
			t.Fatal("wrong host")
		}
	}
	p.Pair.JobUID = p.JobUID
	if Valid(p) {
		t.Fatal("reused Job")
	}
	p.Pair.JobUID = peerJob
	p.Placement.Peer.Node = p.Placement.Node
	if Valid(p) {
		t.Fatal("duplicate host")
	}
}

func TestPairNetworkScope(t *testing.T) {
	p := pairPlan()
	net := groupNetwork(p)
	if metadata(net)["ownerReferences"].([]any)[0].(obj)["uid"] != testJob {
		t.Fatal("orphan rule")
	}
	spec := field(net, "spec")
	for key, f := range map[string]string{"ingress": "from", "egress": "to"} {
		rule := spec[key].([]any)[0].(obj)
		peer := rule[f].([]any)[0].(obj)
		if len(peer) != 1 || compare(field(field(peer, "podSelector"), "matchLabels"), taskLabels(p), "labels") != nil ||
			rule["ports"].([]any)[0].(obj)["protocol"] != "TCP" {
			t.Fatal("unexpected group network")
		}
	}
}

func TestFailurePeerUsesTheSameAttestedSnapshot(t *testing.T) {
	p := pairPlan()
	p.PodUID, p.Pair.JobUID, p.Pair.PodUID = testPod, peerJob, "57eaa875-148c-4616-91aa-274161a174e9"
	p.Placement.Confirmed, p.Placement.Peer.Confirmed = true, true
	p.Pair.LeaderIP = "172.20.1.31"
	now := time.Now().UTC()
	start := now.Add(-10 * time.Second).Format(time.RFC3339Nano)
	var pods []obj
	for rank := range p.Pair.Members {
		p.Pair.Members[rank].Status = "running"
		member := forRank(p, rank)
		pod := fixturePod(member)
		metadata(pod)["uid"] = member.PodUID
		field(pod, "spec")["nodeName"] = memberPlacement(member).Node
		pod["status"] = obj{"phase": "Running", "containerStatuses": []any{obj{"state": obj{"running": obj{"startedAt": start}}}}}
		pods = append(pods, pod)
	}
	report := Report{Event: "failed", Reason: "oom", GPUInterval: &policy.GPUInterval{StartedAt: now.Add(-5 * time.Second), FinishedAt: &now}}
	for rank := range pods {
		other := forRank(p, 1-rank)
		sample := failurePeer(p, rank, report, pods, now)
		if sample == nil || sample.Interval.FinishedAt != nil || sample.PodUID != other.PodUID || sample.JobUID != other.JobUID ||
			sample.Node != memberPlacement(other).Node || sample.ObservedAt != now {
			t.Fatal("wrong running sibling", rank, sample)
		}
	}
	if failurePeer(p, 0, report, pods[:1], now) != nil || failurePeer(p, 0, report, append(pods, pods[1]), now) != nil {
		t.Fatal("accepted missing or ambiguous peer")
	}
	metadata(pods[1])["deletionTimestamp"] = now.Format(time.RFC3339Nano)
	if failurePeer(p, 0, report, pods, now) != nil {
		t.Fatal("terminating peer treated as running")
	}
	term := obj{"startedAt": start, "finishedAt": now.Format(time.RFC3339Nano), "exitCode": float64(1)}
	pods[1]["status"] = obj{"phase": "Failed", "containerStatuses": []any{obj{"state": obj{"terminated": term}}}}
	sample := failurePeer(p, 0, report, pods, now)
	if sample == nil || sample.Interval.FinishedAt == nil || !sample.Interval.FinishedAt.Equal(now) {
		t.Fatal("lost terminal evidence")
	}
	metadata(pods[1])["uid"] = testJob
	if failurePeer(p, 0, report, pods, now) != nil {
		t.Fatal("accepted replacement peer")
	}
}
