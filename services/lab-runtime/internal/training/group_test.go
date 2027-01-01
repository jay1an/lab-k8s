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
