package admission

import (
	"context"
	"errors"

	"lab.example.org/lab-runtime/internal/davrelease"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Validate the complete optional extension against the live claim. The
// original workload (including the installer) still goes through static
// policy. Only the existing three-volume template check uses the base.
func (h *Handler) davBase(ctx context.Context, req *admissionRequest, w *Workload, info namespaceInfo) (*Workload, error) {
	if len(w.PodSpec.InitContainers) == 0 {
		return w, nil
	}
	if info.Suspended || !info.HomeReady || req.Namespace != policy.NamespaceFor(info.Owner) ||
		info.HomeClaim != policy.HomeClaimFor(info.Owner) || info.ExchangeUID < 10000 {
		return nil, errors.New("personal DAV needs a ready owner Home")
	}
	obj, ok := decodeAdmissionObject(req.Object)
	if !ok {
		return nil, errors.New("personal DAV object is missing")
	}
	spec := mapOf(obj, "spec")
	if w.Kind != "Pod" {
		spec = mapOf(mapOf(spec, "template"), "spec")
	}
	base, handle, err := davrelease.Base(spec, info.HomeClaim)
	if err != nil || handle == "" || handle == info.ExchangeVolumeHandle {
		return nil, errors.New("personal DAV layout or volume is not approved")
	}
	pvc, found, err := h.Client.GetObject(ctx, project.PVClaimResource, req.Namespace, info.HomeClaim)
	if err != nil || !found || !davHomeBound(pvc, info, handle) {
		return nil, errors.New("personal DAV requires the current Longhorn Home binding")
	}
	out := *w
	out.PodSpec = PodSpec{}
	if err := remarshal(base, &out.PodSpec); err != nil {
		return nil, err
	}
	return &out, nil
}

func davHomeBound(pvc map[string]any, info namespaceInfo, handle string) bool {
	meta := mapOf(pvc, "metadata")
	labels := mapOf(meta, "labels")
	spec := mapOf(pvc, "spec")
	return meta["name"] == info.HomeClaim && meta["namespace"] == policy.NamespaceFor(info.Owner) &&
		meta["deletionTimestamp"] == nil && "pvc-"+stringValue(meta["uid"]) == handle &&
		labels[project.OwnerIDLabel] == info.Owner && labels["lab.example/home-backend"] == "longhorn" &&
		spec["volumeName"] == handle && spec["storageClassName"] == "lab-home-longhorn" &&
		containsString(spec["accessModes"], "ReadWriteMany") && mapOf(pvc, "status")["phase"] == "Bound"
}
