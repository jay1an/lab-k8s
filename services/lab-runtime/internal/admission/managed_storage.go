package admission

import (
	"context"
	"fmt"
	"slices"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// reviewStorageWorkload handles only dedicated storage roles and managed
// workloads. A nil response delegates an ordinary workspace to Policy.
func (h *Handler) reviewStorageWorkload(ctx context.Context, req *admissionRequest, resp *admissionResponse, workload *Workload, info namespaceInfo, caller string) *admissionResponse {
	// Exchange publisher identities are not ordinary workspace callers. They
	// may enter only their own controlled path; do this before binding,
	// home-init, or any Policy decision so an ordinary workload can never be
	// laundered through the normal workspace path.
	switch caller {
	case "exchange-publisher":
		if workload.Kind == "Pod" && workload.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue {
			return h.reviewExchangeBootstrap(ctx, req, resp, workload, info, caller)
		}
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap publisher may only submit the controlled bootstrap Pod")
	case "exchange-dav-publisher":
		if workload.Kind == "Deployment" && workload.PodLabels[project.DAVAppLabel] == project.DAVAppValue {
			return h.reviewExchangeDAV(ctx, req, resp, workload, info, caller)
		}
		return h.deny(resp, decision.CodeAccessDenied, "DAV publisher may only submit the controlled DAV Deployment")
	}

	if workload.PodLabels[project.DAVAppLabel] == project.DAVAppValue {
		return h.reviewExchangeDAV(ctx, req, resp, workload, info, caller)
	}
	if workload.PodLabels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue {
		return h.reviewExchangeBootstrap(ctx, req, resp, workload, info, caller)
	}
	if workload.PodLabels["lab.example/home-init"] == "true" {
		return h.reviewHomeInit(ctx, req, resp, workload, info, caller)
	}
	return nil
}

// Only the controller may request a short grace period for an idle personal disk.
func (h *Handler) reviewHomeGrace(ctx context.Context, req *admissionRequest, resp *admissionResponse, info namespaceInfo, caller string) *admissionResponse {
	if req.Operation != "CREATE" || caller != "runtime" || h.Namespace == "" || h.ServiceAccount == "" ||
		req.Kind.Kind != "Pod" || req.Kind.Group != "" || req.Kind.Version != "v1" ||
		req.Resource.Group != "" || req.Resource.Version != "v1" || req.Resource.Resource != "pods" ||
		(req.Name != "" && req.Name != homegrace.Name) || !slices.Contains(h.HomeGraceOwners, info.Owner) ||
		!info.HomeReady || info.HomeClaim != policy.HomeClaimFor(info.Owner) {
		return h.deny(resp, decision.CodeAccessDenied, "only Runtime may create an enabled home grace Pod")
	}
	raw, _ := decodeAdmissionObject(req.Object)
	binding, ok := homegrace.Match(raw, info.Owner, false)
	if !ok || (binding.TaskID() != "" && !(h.ManagedStudents && info.ManagedTraining) && !slices.Contains(h.TrainingOwners, info.Owner)) ||
		binding.Check(ctx, h.Client, h.TrainingPolicy) != nil {
		return h.deny(resp, decision.CodeSecurityRule, "home grace requires the exact Pod, live workload, and bound personal volume")
	}
	return resp
}

// reviewHomeInit is the narrow management path for the controlled Home
// initialization Pod. It never calls the user's CPU/GPU decision and cannot be
// used by an ordinary workspace or the shared provisioner.
func (h *Handler) reviewHomeInit(ctx context.Context, req *admissionRequest, resp *admissionResponse, w *Workload, info namespaceInfo, caller string) *admissionResponse {
	if caller != "runtime" {
		return h.deny(resp, decision.CodeAccessDenied, "Home initialization is reserved for the Runtime service identity")
	}
	labels := w.PodLabels
	owner, claim, pvcUID := labels[project.OwnerIDLabel], labels["lab.example/home-claim"], labels["lab.example/pvc-uid"]
	uidRaw, gidRaw := labels["lab.example/home-uid"], labels["lab.example/home-gid"]
	if owner != info.Owner || claim == "" || pvcUID == "" || uidRaw == "" || gidRaw == "" {
		return h.deny(resp, decision.CodeAccessDenied, "Home init labels are incomplete or cross-owner")
	}
	uid, gid := int64(0), int64(0)
	if _, err := fmt.Sscanf(uidRaw, "%d", &uid); err != nil || uid < 10000 {
		return h.deny(resp, decision.CodeAccessDenied, "Home init uid is not a registered platform id")
	}
	if _, err := fmt.Sscanf(gidRaw, "%d", &gid); err != nil || gid < 10000 {
		return h.deny(resp, decision.CodeAccessDenied, "Home init gid is not a registered platform id")
	}
	if h.HomeInitImage == "" || len(w.PodSpec.Containers) != 1 || w.PodSpec.Containers[0].Image != h.HomeInitImage {
		return h.deny(resp, decision.CodeSecurityRule, "Home init must use the configured fixed tool image")
	}
	if w.PodSpec.HostNetwork || w.PodSpec.HostPID || w.PodSpec.HostIPC || w.PodSpec.NodeName != "" {
		return h.deny(resp, decision.CodeSecurityRule, "Home init may not use host namespaces or a fixed node")
	}
	if len(w.PodSpec.InitContainers) > 0 || len(w.PodSpec.EphemeralContainers) > 0 {
		return h.deny(resp, decision.CodeSecurityRule, "Home init may not add init/ephemeral containers")
	}
	if len(w.PodSpec.Volumes) != 1 || mapOf(w.PodSpec.Volumes[0], "persistentVolumeClaim")["claimName"] != claim {
		return h.deny(resp, decision.CodeSecurityRule, "Home init may mount only the owner's Home claim")
	}
	pvc, found, err := h.Client.GetObject(ctx, project.PVClaimResource, req.Namespace, claim)
	if err != nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "cannot read the Home claim: "+err.Error())
	}
	if !found {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim does not exist")
	}
	meta, _ := pvc["metadata"].(map[string]any)
	if got, _ := meta["uid"].(string); got != pvcUID {
		return h.deny(resp, decision.CodeAccessDenied, "Home init pvc_uid is not the current claim instance")
	}
	if l, _ := meta["labels"].(map[string]any); l[project.OwnerIDLabel] != info.Owner {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim belongs to another owner")
	}
	spec := mapOf(pvc, "spec")
	if spec["storageClassName"] != "lab-home-longhorn" || !containsString(spec["accessModes"], "ReadWriteMany") {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim is not the Longhorn RWX class")
	}
	if phase := mapOf(pvc, "status")["phase"]; phase != "Bound" {
		return h.deny(resp, decision.CodeAccessDenied, "the Home claim is not Bound")
	}
	constraints := decision.Constraints{HomeClaim: claim, HomeUID: uid, HomeGID: gid}
	if violations := staticViolationsForRequest(req, w, constraints, info.Owner, ""); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}
	resp.AuditAnnotations = map[string]string{"lab.example/owner-id": info.Owner,
		"lab.example/home-init": "true", "lab.example/pvc-uid": pvcUID}
	return resp
}
