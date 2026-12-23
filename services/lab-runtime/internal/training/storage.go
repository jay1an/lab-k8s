package training

import (
	"context"
	"fmt"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

// Pin the observed PVC identity as well as the deterministic claim name.
func CheckHome(ctx context.Context, c *kube.Client, p Plan) error {
	if !Valid(p) {
		return fmt.Errorf("invalid training identity")
	}
	name := policy.HomeClaimFor(p.Owner)
	claim, found, err := c.GetObject(ctx, kube.Core("persistentvolumeclaims"), Namespace(p), name)
	if err != nil || !found {
		return fmt.Errorf("personal volume unavailable")
	}
	spec := field(claim, "spec")
	modes, _ := spec["accessModes"].([]any)
	if metadata(claim)["deletionTimestamp"] != nil || metadata(claim)["namespace"] != Namespace(p) || metadata(claim)["name"] != name ||
		spec["storageClassName"] != "lab-home-longhorn" || spec["volumeName"] != p.Volume || "pvc-"+UID(claim) != p.Volume ||
		field(claim, "status")["phase"] != "Bound" || len(modes) != 1 || modes[0] != "ReadWriteMany" {
		return fmt.Errorf("personal volume changed")
	}
	return nil
}
