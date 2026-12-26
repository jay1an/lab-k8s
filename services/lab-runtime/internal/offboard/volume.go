package offboard

import (
	"context"
	"errors"
	"fmt"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func namespaceRevocationEffective(ns map[string]any, ex *policy.ExchangeProjection) bool {
	meta := nestedMap(ns, "metadata")
	ann := stringMap(meta["annotations"])
	return ann[project.ExchangePhaseAnno] == "revoked" &&
		ann[project.ExchangeStorageAnno] == ex.StorageID &&
		ann[project.ExchangeClaimAnno] == ex.Claim &&
		ann[project.ExchangeGenerationAnno] == strconv.FormatInt(ex.Generation, 10)
}

func namespaceVolumeEvidence(ns map[string]any, ex *policy.ExchangeProjection) error {
	ann := stringMap(nestedMap(ns, "metadata")["annotations"])
	if ann[project.ExchangePVCUIDAnno] == "" || ann[project.ExchangeVolumeHandleAnno] == "" {
		return errors.New("namespace lacks PVC UID or volume handle evidence")
	}
	if ann[project.ExchangePVCUIDAnno] != ex.PVCUID || ann[project.ExchangeVolumeHandleAnno] != ex.VolumeHandle {
		return errors.New("namespace PVC UID/volume handle disagrees with Policy evidence")
	}
	return nil
}

func bindingEvidencePresent(ex *policy.ExchangeProjection) error {
	if ex == nil {
		return errors.New("exchange binding is missing")
	}
	if ex.StorageID == "" || ex.Claim != "exchange-"+ex.StorageID || ex.Generation < 1 ||
		!uuidPattern.MatchString(ex.PVCUID) || !strings.HasPrefix(ex.VolumeHandle, "pvc-") {
		return errors.New("exchange binding lacks valid PVC UID or volume handle evidence")
	}
	return nil
}

func (e *Executor) verifyRealVolume(ctx context.Context, user policy.User, ex *policy.ExchangeProjection) error {
	if err := bindingEvidencePresent(ex); err != nil {
		return err
	}
	pvc, found, err := e.Kube.GetObject(ctx, project.PVClaimResource, user.Namespace, ex.Claim)
	if err != nil {
		return fmt.Errorf("read real exchange PVC: %w", err)
	}
	if !found {
		return errors.New("real exchange PVC is missing")
	}
	meta := nestedMap(pvc, "metadata")
	spec := nestedMap(pvc, "spec")
	labels := stringMap(meta["labels"])
	annotations := stringMap(meta["annotations"])
	if stringValue(meta["uid"]) != ex.PVCUID {
		return errors.New("real exchange PVC UID disagrees with Policy/namespace evidence")
	}
	if labels[project.OwnerIDLabel] != user.UserID {
		return errors.New("real exchange PVC owner disagrees with the configured owner")
	}
	if annotations[project.ExchangeEnabledAnno] != "true" ||
		annotations[project.StorageIDLabel] != ex.StorageID ||
		annotations[project.ExchangeStorageAnno] != ex.StorageID {
		return errors.New("real exchange PVC annotations disagree with the revocation binding")
	}
	creationRaw := annotations[project.BootstrapGenerationLabel]
	creationGeneration, parseErr := strconv.ParseInt(creationRaw, 10, 64)
	if parseErr != nil || creationGeneration < 1 || ex.Generation < 2 || creationGeneration >= ex.Generation {
		return errors.New("real exchange PVC creation generation is future, missing, or not older than the revocation events")
	}
	if stringValue(spec["storageClassName"]) != project.ExchangeStorageClass ||
		!containsString(spec["accessModes"], "ReadWriteMany") ||
		(spec["volumeMode"] != nil && stringValue(spec["volumeMode"]) != "Filesystem") ||
		spec["dataSource"] != nil || spec["selector"] != nil || !exchangeCapacity(spec) {
		return errors.New("real exchange PVC class/mode/capacity is not the trusted binding")
	}
	pvName := stringValue(spec["volumeName"])
	if !strings.HasPrefix(pvName, "pvc-") {
		return errors.New("real exchange PVC is not bound to a dynamic pvc-* PV")
	}
	pv, found, err := e.Kube.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil {
		return fmt.Errorf("read real exchange PV: %w", err)
	}
	if !found {
		return errors.New("real exchange PV is missing")
	}
	pvSpec := nestedMap(pv, "spec")
	claimRef := nestedMap(pvSpec, "claimRef")
	csi := nestedMap(pvSpec, "csi")
	if stringValue(claimRef["namespace"]) != user.Namespace || stringValue(claimRef["name"]) != ex.Claim ||
		stringValue(claimRef["uid"]) != ex.PVCUID {
		return errors.New("real exchange PV claimRef UID/name/namespace disagrees with the binding")
	}
	if stringValue(pvSpec["storageClassName"]) != project.ExchangeStorageClass ||
		stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" ||
		!containsString(pvSpec["accessModes"], "ReadWriteMany") ||
		stringValue(csi["driver"]) != "driver.longhorn.io" ||
		stringValue(csi["volumeHandle"]) != ex.VolumeHandle ||
		!exchangeCapacity(pvSpec) {
		return errors.New("real exchange PV class/Retain/handle/capacity disagrees with the binding")
	}
	return nil
}

func exchangeCapacity(spec map[string]any) bool {
	for _, m := range []map[string]any{
		nestedMap(nestedMap(spec, "resources"), "requests"),
		nestedMap(spec, "capacity"),
	} {
		if q := stringValue(m["storage"]); q != "" {
			parsed, err := project.ParseMemoryBytes(q)
			return err == nil && parsed == 10<<30
		}
	}
	return false
}

func containsString(values any, want string) bool {
	items, _ := values.([]any)
	for _, item := range items {
		if stringValue(item) == want {
			return true
		}
	}
	return false
}

func nestedMap(obj map[string]any, key string) map[string]any {
	if v, ok := obj[key].(map[string]any); ok {
		return v
	}
	return map[string]any{}
}

func stringValue(v any) string { s, _ := v.(string); return s }

func stringMap(v any) map[string]string {
	raw, ok := v.(map[string]any)
	if !ok {
		return nil
	}
	out := make(map[string]string, len(raw))
	for k, value := range raw {
		out[k] = stringValue(value)
	}
	return out
}
