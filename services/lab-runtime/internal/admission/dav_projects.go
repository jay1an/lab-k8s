package admission

import (
	"context"
	"reflect"
	"strings"

	"lab.example.org/lab-runtime/internal/davrelease"
	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Home-only DAV has no exchange entitlement. It must not inherit the
// experiment claim allowlist, including when a retired disk is retained.
func (h *Handler) reviewProjectDAV(ctx context.Context, req *admissionRequest, resp *admissionResponse, w *Workload, info namespaceInfo, caller string) *admissionResponse {
	binding := davrelease.Projects{ID: info.ProjectViewID, Claim: info.HomeClaim, Handle: info.ProjectHandle, UID: info.ProjectUID}
	if info.Suspended || !info.HomeReady || req.Namespace != policy.NamespaceFor(info.Owner) ||
		w.Namespace != req.Namespace || binding.Claim != policy.HomeClaimFor(info.Owner) ||
		info.ExchangeVolumeHandle == binding.Handle || info.ExchangeStorageID == binding.ID ||
		(info.ExchangePhase != "" && info.ExchangePhase != "revoked") ||
		!trustedExchangeImage(h.ExchangeDAVImage) {
		return h.deny(resp, decision.CodeAccessDenied, "project views require one ready Home and no active experiment disk")
	}
	pvc, found, err := h.Client.GetObject(ctx, project.PVClaimResource, req.Namespace, binding.Claim)
	if err != nil || !found || !davHomeBound(pvc, info, binding.Handle) {
		return h.deny(resp, decision.CodeAccessDenied, "project views do not match the current Home")
	}
	obj, ok := decodeAdmissionObject(req.Object)
	direct := w.Kind == "Deployment" && caller == "exchange-dav-publisher"
	child := (w.Kind == "ReplicaSet" || w.Kind == "Pod") && caller == "controller"
	scheduled := nodeNameUpdateAllowed(req, w, info.Owner, "")
	if !ok || (!direct && !child) || !h.projectChain(ctx, obj, w.Kind, info, binding, scheduled) {
		return h.deny(resp, decision.CodeAccessDenied, "invalid project view template or controller chain")
	}
	constraints := decision.Constraints{HomeClaim: binding.Claim, HomeUID: binding.UID, HomeGID: binding.UID}
	if violations := staticViolationsForRequest(req, w, constraints, info.Owner, ""); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}
	resp.AuditAnnotations = map[string]string{project.ProjectViewAnno: binding.ID, project.OwnerIDLabel: info.Owner}
	h.mu.Lock()
	h.allowed++
	h.mu.Unlock()
	return resp
}

// Validate every link by UID and exact executable. A label alone cannot
// authorize an orphan or a former service with a recycled name.
func (h *Handler) projectChain(ctx context.Context, obj map[string]any, kind string, info namespaceInfo, b davrelease.Projects, scheduled bool) bool {
	namespace := policy.NamespaceFor(info.Owner)
	meta, spec := mapOf(obj, "metadata"), mapOf(obj, "spec")
	labels := stringMap(meta["labels"])
	if meta["namespace"] != namespace || labels[project.DAVAppLabel] != project.DAVAppValue || labels[project.StorageIDLabel] != b.ID {
		return false
	}
	podMeta, pod := meta, spec
	if kind != "Pod" {
		template := mapOf(spec, "template")
		podMeta, pod = mapOf(template, "metadata"), mapOf(template, "spec")
		if spec["replicas"] != float64(1) {
			return false
		}
	}
	podLabels := stringMap(podMeta["labels"])
	if podLabels[project.DAVAppLabel] != project.DAVAppValue || podLabels[project.StorageIDLabel] != b.ID ||
		podLabels[project.OwnerIDLabel] != info.Owner || podLabels[project.ExchangeGenerationLabel] != "1" ||
		!b.Match(pod, h.ExchangeDAVImage, kind == "Pod", scheduled) {
		return false
	}
	name := "exchange-dav-" + b.ID
	if kind == "Deployment" {
		want := map[string]any{"matchLabels": map[string]any{project.DAVAppLabel: project.DAVAppValue, project.StorageIDLabel: b.ID}}
		return meta["name"] == name && mapOf(spec, "strategy")["type"] == "Recreate" && reflect.DeepEqual(spec["selector"], want) &&
			meta["ownerReferences"] == nil
	}
	parentKind, resource := "Deployment", project.DeploymentResource
	if kind == "Pod" {
		parentKind, resource = "ReplicaSet", project.ReplicaSetResource
	}
	ref, ok := controllerRef(ownerRefs(meta["ownerReferences"]))
	if !ok || ref.UID == "" || ref.Kind != parentKind || ref.APIVersion != "apps/v1" ||
		(kind == "ReplicaSet" && ref.Name != name) || (kind == "Pod" && !strings.HasPrefix(ref.Name, name+"-")) {
		return false
	}
	parent, ok, err := h.Client.GetObject(ctx, resource, namespace, ref.Name)
	pm := mapOf(parent, "metadata")
	return err == nil && ok && pm["uid"] == ref.UID && pm["name"] == ref.Name && pm["deletionTimestamp"] == nil &&
		h.projectChain(ctx, parent, parentKind, info, b, false)
}
