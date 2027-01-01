package training

import (
	"context"
	"fmt"

	"lab.example.org/lab-runtime/internal/project"
)

// Both endpoints must be training containers of this job in this namespace.
// NCCL creates additional TCP sockets after rendezvous. No CIDR, DNS access,
// workspace traffic or published Service is required. The primary Job owns
// the rule, so even if Runtime restarts normal Job deletion reclaims it.
func groupNetwork(p Plan) obj {
	labels := taskLabels(p)
	selector := obj{"matchLabels": labels}
	targets := []any{obj{"podSelector": selector}}
	ports := []any{obj{"protocol": "TCP"}}
	return obj{
		"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
		"metadata": obj{"name": Name(p), "namespace": Namespace(p), "labels": labels,
			"ownerReferences": []any{obj{"kind": "Job", "apiVersion": "batch/v1", "name": Name(p), "uid": p.JobUID, "controller": true}}},
		"spec": obj{"podSelector": selector, "policyTypes": []any{"Ingress", "Egress"},
			"ingress": []any{obj{"from": targets, "ports": ports}},
			"egress":  []any{obj{"to": targets, "ports": ports}}},
	}
}

func (c *Controller) ensurePeerPolicy(ctx context.Context, p Plan) error {
	if !Valid(p) || p.Pair == nil || p.NodeRank != 0 || p.JobUID == "" {
		return fmt.Errorf("unbound training group")
	}
	want := groupNetwork(p)
	obj, found, err := c.Kube.GetObject(ctx, project.NetworkPolicyRes, Namespace(p), Name(p))
	if err != nil {
		return fmt.Errorf("training network lookup failed")
	}
	if !found {
		obj, err = c.Kube.CreateObject(ctx, project.NetworkPolicyRes, Namespace(p), want)
		if err != nil {
			return fmt.Errorf("training network installation not confirmed")
		}
	}
	actual := metadata(obj)
	if actual["deletionTimestamp"] != nil || actual["namespace"] != Namespace(p) || actual["name"] != Name(p) ||
		compare(metadata(want)["ownerReferences"], actual["ownerReferences"], "net.owner") != nil ||
		compare(metadata(want)["labels"], actual["labels"], "net.labels") != nil {
		return fmt.Errorf("training network identity changed")
	}
	return compare(want["spec"], obj["spec"], "net.spec")
}
