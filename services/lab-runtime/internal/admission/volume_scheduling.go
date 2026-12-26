package admission

import (
	"reflect"
	"strconv"

	"lab.example.org/lab-runtime/internal/exchangevolume"
	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
	"lab.example.org/lab-runtime/internal/project"
)

const schedulingError = "longhorn.io/volume-scheduling-error"

// Longhorn's volume controller reports a scheduling condition on a PV. It
// is not the CSI provisioner, a claim writer or a workspace identity.
func (h *Handler) isVolumeReporter(username string) bool {
	ns, _ := h.exchangeProvisionerIdentity()
	return username == "system:serviceaccount:"+ns+":longhorn-service-account"
}

// Only a changed string at this one annotation can be reported. A binding,
// finalizer, quota, status or label change must follow the normal controller
// rules. The API server updates managedFields when ownership is recorded.
func schedulingReportOnly(req *admissionRequest, before, after map[string]any) bool {
	if req.Operation != "UPDATE" || req.Namespace != "" || req.SubResource != "" ||
		req.Kind != (groupVersionKind{Version: "v1", Kind: "PersistentVolume"}) ||
		req.Resource != (groupVersionResource{Version: "v1", Resource: "persistentvolumes"}) {
		return false
	}
	meta := mapOf(after, "metadata")
	if after["apiVersion"] != "v1" || after["kind"] != req.Kind.Kind ||
		meta["name"] != req.Name || meta["deletionTimestamp"] != nil ||
		!uuidPattern.MatchString(stringValue(meta["uid"])) || stringValue(meta["resourceVersion"]) == "" ||
		mapOf(after, "status")["phase"] != "Bound" {
		return false
	}
	value, ok := mapOf(meta, "annotations")[schedulingError].(string)
	if !ok {
		return false
	}
	if raw, found := mapOf(before, "metadata")["annotations"]; found {
		annotations, valid := raw.(map[string]any)
		if !valid {
			return false
		}
		if old, present := annotations[schedulingError]; present {
			if previous, valid := old.(string); !valid || previous == value {
				return false
			}
		}
	}
	normalize := func(obj map[string]any) map[string]any {
		obj = cloneMap(obj)
		meta := mapOf(obj, "metadata")
		delete(meta, "managedFields")
		annotations := mapOf(meta, "annotations")
		delete(annotations, schedulingError)
		if len(annotations) == 0 {
			delete(meta, "annotations")
		}
		return obj
	}
	return reflect.DeepEqual(normalize(before), normalize(after))
}

// The caller already checked PV class, CSI driver, retention, capacity,
// owner namespace, storage ID and claimRef UID against the live PVC.
// A retired disk is still bound for retention. Its scheduling condition
// may change, but its creation generation must predate revocation.
func reportMatchesClaim(info namespaceInfo, pv, pvc map[string]any) bool {
	pvSpec, spec := mapOf(pv, "spec"), mapOf(pvc, "spec")
	ref, meta := mapOf(pvSpec, "claimRef"), mapOf(pvc, "metadata")
	if !uuidPattern.MatchString(info.ExchangePVCUID) || meta["uid"] != info.ExchangePVCUID ||
		meta["name"] != ref["name"] || meta["namespace"] != ref["namespace"] ||
		info.ExchangeVolumeHandle != "pvc-"+info.ExchangePVCUID ||
		mapOf(pv, "metadata")["name"] != info.ExchangeVolumeHandle ||
		mapOf(pvSpec, "csi")["volumeHandle"] != info.ExchangeVolumeHandle ||
		meta["deletionTimestamp"] != nil || spec["volumeName"] != info.ExchangeVolumeHandle ||
		mapOf(pvc, "status")["phase"] != "Bound" ||
		!exchangeFilesystemClaim(spec) || !exchangevolume.ValidClaimCapacity(spec) {
		return false
	}
	ann := stringMap(meta["annotations"])
	created, err := strconv.ParseInt(ann[project.BootstrapGenerationLabel], 10, 64)
	if err != nil || created <= 0 {
		return false
	}
	switch info.ExchangePhase {
	case "ready":
		if created != info.ExchangeGeneration {
			return false
		}
	case "revoked":
		if !binding.CreatedForRevocation(created, info.ExchangeGeneration) {
			return false
		}
	default:
		return false
	}
	return validateExchangePVCIdentity(stringMap(meta["labels"]), ann, info.Owner, info.ExchangeStorageID, created) == nil
}
