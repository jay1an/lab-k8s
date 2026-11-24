package controller

import (
	"context"
	"fmt"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// reportSSDBinding reads the actual PV/PVC from the Kubernetes API and reports
// the binding observation to the policy server. The backend never gets
// Kubernetes credentials; this controller owns the volume objects.
func (c *Controller) reportSSDBinding(ctx context.Context, user policy.User, ssd *desired.SSD) error {
	if ssd == nil || !ssd.BackendReady || ssd.SpaceID == "" || ssd.PV == "" || ssd.Claim == "" {
		return nil
	}
	namespace := desired.Namespace(user.UserID)
	pv, pvOK, err := c.Client.GetObject(ctx, project.PVResource, "", ssd.PV)
	if err != nil {
		return fmt.Errorf("read ssd pv: %w", err)
	}
	pvc, pvcOK, err := c.Client.GetObject(ctx, project.PVClaimResource, namespace, ssd.Claim)
	if err != nil {
		return fmt.Errorf("read ssd pvc: %w", err)
	}
	ready := pvOK && pvcOK
	evidence := policy.SSDBindingEvidence{SpaceID: ssd.SpaceID, PV: ssd.PV, Claim: ssd.Claim,
		Server: ssd.NFSServer, Share: ssd.NFSPath, CapacityBytes: ssd.CapacityBytes}
	if ready {
		pvMeta, _ := pv["metadata"].(map[string]any)
		pvcMeta, _ := pvc["metadata"].(map[string]any)
		evidence.PVUID, _ = pvMeta["uid"].(string)
		evidence.PVCUID, _ = pvcMeta["uid"].(string)
		claimRef := nestedMap(nestedMap(pv, "spec"), "claimRef")
		evidence.ClaimRefUID, _ = claimRef["uid"].(string)
		evidence.ClaimRefName, _ = claimRef["name"].(string)
		evidence.ClaimRefNamespace, _ = claimRef["namespace"].(string)
		if !ownLabels(pv, user.UserID) || !ownLabels(pvc, user.UserID) ||
			evidence.SpaceID != labelValue(pv, "lab.example/ssd-space-id") ||
			evidence.SpaceID != labelValue(pvc, "lab.example/ssd-space-id") {
			ready = false
		}
		pvCapacity := quantityBytes(stringValue(nestedMap(nestedMap(pv, "spec"), "capacity")["storage"]))
		pvcCapacity := quantityBytes(stringValue(nestedMap(nestedMap(pvc, "status"), "capacity")["storage"]))
		evidence.CapacityBytes = pvcCapacity
		if pvCapacity < ssd.CapacityBytes || pvcCapacity < ssd.CapacityBytes {
			ready = false
		}
		pvSpec := nestedMap(pv, "spec")
		if !containsString(pvSpec["accessModes"], "ReadWriteMany") || stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" {
			ready = false
		}
		csi := nestedMap(pvSpec, "csi")
		attrs := nestedMap(csi, "volumeAttributes")
		if stringValue(csi["driver"]) != "nfs.csi.k8s.io" ||
			stringValue(attrs["server"]) != ssd.NFSServer || stringValue(attrs["share"]) != ssd.NFSPath {
			ready = false
		}
		pvcSpec := nestedMap(pvc, "spec")
		if stringValue(pvcSpec["volumeName"]) != ssd.PV {
			ready = false
		}
		if claimRef["name"] != ssd.Claim || claimRef["namespace"] != desired.Namespace(user.UserID) ||
			evidence.ClaimRefUID == "" || evidence.ClaimRefUID != evidence.PVCUID || evidence.PVUID == "" {
			ready = false
		}
		if phase := stringValue(nestedMap(pvc, "status")["phase"]); phase != "Bound" {
			ready = false
		}
	}
	evidence.Bound = ready
	if err := c.Policy.ReportSSDBinding(ctx, ssd.SpaceID, user.UserID, ssd.Revision, ready, evidence); err != nil {
		return fmt.Errorf("report ssd binding: %w", err)
	}
	return nil
}

// verifyExistingSSD runs before any Apply. It distinguishes a safe initial
// half-creation (one side already written with this owner's source) from a
// foreign or retained old instance. The returned flags tell the caller which
// verified side to skip re-applying.
func (c *Controller) verifyExistingSSD(ctx context.Context, user policy.User, ssd *desired.SSD, ssdClass string) (skipPV, skipPVC bool, err error) {
	if ssd == nil || !ssd.BackendReady || ssd.PV == "" || ssd.Claim == "" {
		return false, false, nil
	}
	namespace := desired.Namespace(user.UserID)
	pv, pvOK, err := c.Client.GetObject(ctx, project.PVResource, "", ssd.PV)
	if err != nil {
		return false, false, fmt.Errorf("preflight ssd pv: %w", err)
	}
	pvc, pvcOK, err := c.Client.GetObject(ctx, project.PVClaimResource, namespace, ssd.Claim)
	if err != nil {
		return false, false, fmt.Errorf("preflight ssd pvc: %w", err)
	}
	if !pvOK && !pvcOK {
		return false, false, nil
	}
	if pvOK {
		if !ownLabels(pv, user.UserID) || labelValue(pv, "lab.example/ssd-space-id") != ssd.SpaceID {
			return false, false, fmt.Errorf("existing ssd volume belongs to a different owner or space")
		}
		pvSpec := nestedMap(pv, "spec")
		csi := nestedMap(pvSpec, "csi")
		attrs := nestedMap(csi, "volumeAttributes")
		if stringValue(csi["driver"]) != "nfs.csi.k8s.io" ||
			stringValue(attrs["server"]) != ssd.NFSServer || stringValue(attrs["share"]) != ssd.NFSPath {
			return false, false, fmt.Errorf("existing ssd volume source does not match the registered backend")
		}
		if stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" || !containsString(pvSpec["accessModes"], "ReadWriteMany") {
			return false, false, fmt.Errorf("existing ssd volume is not a Retain RWX volume")
		}
		if stringValue(nestedMap(pv, "metadata")["uid"]) == "" {
			return false, false, fmt.Errorf("existing ssd pv has no instance uid")
		}
		claimRef := nestedMap(pvSpec, "claimRef")
		if uid := stringValue(claimRef["uid"]); uid != "" {
			// A retained PV already bound to an old PVC instance must not be
			// reused or "recovered" by creating a new claim.
			if !pvcOK {
				return false, false, fmt.Errorf("retained ssd pv is claimed by a missing or different claim instance")
			}
			if stringValue(nestedMap(pvc, "metadata")["uid"]) != uid {
				return false, false, fmt.Errorf("existing ssd pv claimRef belongs to another claim instance")
			}
			if stringValue(claimRef["name"]) != ssd.Claim || stringValue(claimRef["namespace"]) != namespace {
				return false, false, fmt.Errorf("existing ssd pv is claimed by another object")
			}
		} else if stringValue(claimRef["name"]) != "" && stringValue(claimRef["name"]) != ssd.Claim {
			return false, false, fmt.Errorf("existing ssd pv pre-binds another claim name")
		}
		if pvClass := stringValue(pvSpec["storageClassName"]); pvClass != ssdClass {
			return false, false, fmt.Errorf("existing ssd pv uses class %q, not the configured %q", pvClass, ssdClass)
		}
		if !pvcOK {
			// Safe initial state: the PV was written, the PVC apply failed.
			return true, false, nil
		}
	}
	if pvcOK {
		if pvcClass := stringValue(nestedMap(pvc, "spec")["storageClassName"]); pvcClass != ssdClass {
			return false, false, fmt.Errorf("existing ssd claim uses class %q, not the configured %q", pvcClass, ssdClass)
		}
		if !ownLabels(pvc, user.UserID) || labelValue(pvc, "lab.example/ssd-space-id") != ssd.SpaceID {
			return false, false, fmt.Errorf("existing ssd claim belongs to a different owner or space")
		}
		if stringValue(nestedMap(pvc, "spec")["volumeName"]) != ssd.PV {
			return false, false, fmt.Errorf("existing ssd claim points at another volume")
		}
		if stringValue(nestedMap(pvc, "metadata")["uid"]) == "" {
			return false, false, fmt.Errorf("existing ssd claim has no instance uid")
		}
		if phase := stringValue(nestedMap(pvc, "status")["phase"]); phase == "Bound" && !pvOK {
			return false, false, fmt.Errorf("bound ssd claim has no matching pv")
		}
	}
	if pvOK && pvcOK {
		observed := quantityBytes(stringValue(nestedMap(nestedMap(pvc, "status"), "capacity")["storage"]))
		existingClass := stringValue(nestedMap(pvc, "spec")["storageClassName"])
		pvClass := stringValue(nestedMap(pv, "spec")["storageClassName"])
		if existingClass != ssdClass || pvClass != existingClass {
			if observed < ssd.CapacityBytes {
				return false, false, fmt.Errorf("existing ssd volume uses class %q, not the configured %q; expansion needs an explicit migration", existingClass, ssdClass)
			}
			// Compatible for read-only use; never rewrite the immutable class.
			return true, true, nil
		}
		if observed > 0 && observed < ssd.CapacityBytes {
			// A larger target is a controlled expansion: let the updates flow,
			// but readiness stays false until the API reports the new capacity.
			return false, false, nil
		}
		return true, true, nil
	}
	// PVC exists, PV is missing: the PVC was written before the PV; create the
	// missing PV, do not rewrite the claim.
	return false, true, nil
}

func labelValue(obj map[string]any, key string) string {
	labels := nestedMap(nestedMap(obj, "metadata"), "labels")
	return stringValue(labels[key])
}

func stringValue(v any) string { s, _ := v.(string); return s }

func containsString(v any, want string) bool {
	items, _ := v.([]any)
	for _, item := range items {
		if stringValue(item) == want {
			return true
		}
	}
	return false
}

func quantityBytes(raw string) int64 {
	if raw == "" {
		return 0
	}
	units := map[string]int64{"Ki": 1 << 10, "Mi": 1 << 20, "Gi": 1 << 30, "Ti": 1 << 40}
	mult := int64(1)
	for suffix, value := range units {
		if strings.HasSuffix(raw, suffix) {
			mult = value
			raw = strings.TrimSuffix(raw, suffix)
			break
		}
	}
	value, err := strconv.ParseFloat(raw, 64)
	if err != nil {
		return 0
	}
	return int64(value * float64(mult))
}

func ownLabels(obj map[string]any, owner string) bool {
	meta, _ := obj["metadata"].(map[string]any)
	labels, _ := meta["labels"].(map[string]any)
	value, _ := labels["lab.example/owner-id"].(string)
	return value == owner
}
