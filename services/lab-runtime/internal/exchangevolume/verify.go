// Package exchangevolume validates the same physical exchange volume for
// workspace projection and for admission of read-only training inputs.
package exchangevolume

import (
	"context"
	"fmt"
	"slices"
	"strings"

	"lab.internal/resource-accounting"

	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func nestedMap(m map[string]any, key string) map[string]any {
	value, _ := m[key].(map[string]any)
	return value
}

func stringValue(v any) string { s, _ := v.(string); return s }
func containsString(v any, key string) bool {
	values, _ := v.([]any)
	return slices.Contains(values, any(key))
}

func hasCapacity(quantity string) bool {
	size, valid := accounting.Bytes(quantity)
	return valid && size == binding.CapacityBytes
}

// ValidClaimCapacity never uses a PV's capacity as proof of a requested claim.
func ValidClaimCapacity(spec map[string]any) bool {
	requests := nestedMap(nestedMap(spec, "resources"), "requests")
	return hasCapacity(stringValue(requests["storage"]))
}

func ValidVolumeCapacity(spec map[string]any) bool {
	return hasCapacity(stringValue(nestedMap(spec, "capacity")["storage"]))
}

func Verify(ctx context.Context, client *kube.Client, namespace, owner string, ex *policy.ExchangeProjection) error {
	if ex == nil || ex.Phase != "ready" || binding.ValidateName(ex.StorageID, ex.Claim) != nil ||
		namespace != policy.NamespaceFor(owner) || ex.PVCUID == "" || ex.VolumeHandle == "" {
		return fmt.Errorf("invalid exchange projection")
	}
	pvc, found, err := client.GetObject(ctx, project.PVClaimResource, namespace, ex.Claim)
	if err != nil {
		return fmt.Errorf("read exchange claim: %w", err)
	}
	if !found {
		return fmt.Errorf("exchange claim %q is missing", ex.Claim)
	}
	if meta := nestedMap(pvc, "metadata"); meta["uid"] != ex.PVCUID || meta["deletionTimestamp"] != nil ||
		meta["namespace"] != namespace || meta["name"] != ex.Claim {
		return fmt.Errorf("exchange claim UID does not match the observed binding")
	}
	pvcMeta := nestedMap(pvc, "metadata")
	if nestedMap(pvcMeta, "labels")[project.OwnerIDLabel] != owner {
		return fmt.Errorf("exchange claim owner label does not match")
	}
	if storageID := stringValue(nestedMap(pvcMeta, "annotations")[project.ExchangeStorageAnno]); storageID != ex.StorageID {
		return fmt.Errorf("exchange claim storage-id annotation does not match")
	}
	spec := nestedMap(pvc, "spec")
	if stringValue(spec["storageClassName"]) != project.ExchangeStorageClass ||
		!containsString(spec["accessModes"], "ReadWriteMany") {
		return fmt.Errorf("exchange claim is not the Longhorn RWX class")
	}
	pvName := stringValue(spec["volumeName"])
	if !strings.HasPrefix(pvName, "pvc-") {
		return fmt.Errorf("exchange claim must bind a dynamic pvc-* PV")
	}
	if phase := stringValue(nestedMap(pvc, "status")["phase"]); phase != "Bound" {
		return fmt.Errorf("exchange claim is not Bound")
	}
	if !ValidClaimCapacity(spec) {
		return fmt.Errorf("exchange claim capacity is not %d bytes", binding.CapacityBytes)
	}
	pv, found, err := client.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil {
		return fmt.Errorf("read exchange PV: %w", err)
	}
	if !found || stringValue(nestedMap(pv, "metadata")["name"]) != pvName || nestedMap(pv, "metadata")["deletionTimestamp"] != nil {
		return fmt.Errorf("exchange PV %q is missing", pvName)
	}
	pvSpec := nestedMap(pv, "spec")
	claimRef := nestedMap(pvSpec, "claimRef")
	if stringValue(claimRef["namespace"]) != namespace || stringValue(claimRef["name"]) != ex.Claim ||
		stringValue(claimRef["uid"]) != ex.PVCUID {
		return fmt.Errorf("exchange PV claimRef does not match the current claim")
	}
	if stringValue(pvSpec["storageClassName"]) != project.ExchangeStorageClass ||
		stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" ||
		!containsString(pvSpec["accessModes"], "ReadWriteMany") {
		return fmt.Errorf("exchange PV is not a Retain RWX exchange volume")
	}
	csi := nestedMap(pvSpec, "csi")
	if stringValue(csi["driver"]) != "driver.longhorn.io" || stringValue(csi["volumeHandle"]) != ex.VolumeHandle {
		return fmt.Errorf("exchange PV CSI binding does not match")
	}
	if !ValidVolumeCapacity(pvSpec) {
		return fmt.Errorf("exchange PV capacity is not %d bytes", binding.CapacityBytes)
	}
	return nil
}
