package admission

import (
	"context"
	"reflect"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

func exchangePodLabelsMatch(labels map[string]string, storageID, owner, generation string) bool {
	return labels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue &&
		labels[project.StorageIDLabel] == storageID &&
		labels[project.OwnerIDLabel] == owner &&
		labels[project.BootstrapGenerationLabel] == generation
}

func (h *Handler) exchangeProvisionerIdentity() (string, string) {
	ns, sa := h.ExchangeProvisionerNamespace, h.ExchangeProvisionerServiceAccount
	if ns == "" {
		ns = "longhorn-system"
	}
	if sa == "" {
		sa = "longhorn-csi-service-account"
	}
	return ns, sa
}

func (h *Handler) isExchangeProvisioner(username string) bool {
	ns, sa := h.exchangeProvisionerIdentity()
	return username == "system:serviceaccount:"+ns+":"+sa
}

func isTrustedExchangeController(username string) bool {
	switch username {
	case "system:serviceaccount:kube-system:persistent-volume-binder",
		"system:serviceaccount:kube-system:generic-garbage-collector":
		return true
	}
	return false
}

// reviewExchangeBootstrap admits only the controlled W1 bootstrap Pod. The
// caller must be the trusted publisher/runtime identity, the binding pending,
// and the actual PVC/PV must prove the ready-to-initialize volume.
func (h *Handler) reviewExchangeBootstrap(ctx context.Context, req *admissionRequest, resp *admissionResponse, w *Workload, info namespaceInfo, caller string) *admissionResponse {
	if caller != "exchange-publisher" {
		return h.deny(resp, decision.CodeAccessDenied, "exchange bootstrap is reserved for the controlled storage publisher")
	}
	if h.ExchangeBootstrapImage == "" || !trustedExchangeImage(h.ExchangeBootstrapImage) {
		return h.deny(resp, decision.CodePolicyUnavailable, "exchange bootstrap image is not configured with a trusted digest")
	}
	if w.Kind != "Pod" || info.Owner == "" || info.ExchangePhase != "pending" || info.ExchangeStorageID == "" || info.ExchangeClaim == "" {
		return h.deny(resp, decision.CodeAccessDenied, "exchange bootstrap requires a pending managed binding")
	}
	if !exchangeIDPattern.MatchString(info.ExchangeStorageID) || info.ExchangeClaim != "exchange-"+info.ExchangeStorageID || info.ExchangeUID < 1000 || info.ExchangeUID > 2147483646 {
		return h.deny(resp, decision.CodeAccessDenied, "exchange bootstrap binding is incomplete")
	}
	storageID := info.ExchangeStorageID
	if w.Name != "exchange-bootstrap-"+storageID {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap Pod must be named exchange-bootstrap-<storage_id>")
	}
	if !exchangePodLabelsMatch(w.PodLabels, storageID, info.Owner, strconv.FormatInt(info.ExchangeGeneration, 10)) {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap labels do not match the pending exchange binding")
	}
	if w.PodSpec.NodeName != "" || w.PodSpec.NodeSelector["lab.example/role"] != "compute" {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must be scheduled on a compute node without nodeName")
	}
	if w.PodSpec.AutomountServiceAccountToken == nil || *w.PodSpec.AutomountServiceAccountToken ||
		w.PodSpec.EnableServiceLinks == nil || *w.PodSpec.EnableServiceLinks {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must disable service-account token and service links")
	}
	if w.PodSpec.RestartPolicy != "Never" || w.PodSpec.HostNetwork || w.PodSpec.HostPID || w.PodSpec.HostIPC {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must be a one-shot non-host Pod")
	}
	if h.Client == nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "bootstrap cannot verify the bound PVC/PV")
	}
	pvc, found, err := h.Client.GetObject(ctx, project.PVClaimResource, req.Namespace, info.ExchangeClaim)
	if err != nil || !found {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PVC is not bound")
	}
	pvcMeta := mapOf(pvc, "metadata")
	pvcSpec := mapOf(pvc, "spec")
	pvcUID := stringValue(pvcMeta["uid"])
	pvName := stringValue(pvcSpec["volumeName"])
	if pvcUID == "" || pvName == "" || stringValue(mapOf(pvc, "status")["phase"]) != "Bound" ||
		stringValue(pvcSpec["storageClassName"]) != project.ExchangeStorageClass ||
		!containsString(pvcSpec["accessModes"], "ReadWriteMany") {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PVC identity or binding is invalid")
	}
	if err := validateExchangePVCIdentity(stringMap(pvcMeta["labels"]), stringMap(pvcMeta["annotations"]), info.Owner, storageID, info.ExchangeGeneration); err != nil {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PVC annotations: "+err.Error())
	}
	if !validExchangeCapacity(pvcSpec) {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap exchange PVC must request 10Gi")
	}
	pv, found, err := h.Client.GetObject(ctx, project.PVResource, "", pvName)
	if err != nil || !found {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PV is not bound")
	}
	pvSpec := mapOf(pv, "spec")
	claimRef := mapOf(pvSpec, "claimRef")
	csi := mapOf(pvSpec, "csi")
	handle := stringValue(csi["volumeHandle"])
	if stringValue(claimRef["name"]) != info.ExchangeClaim || stringValue(claimRef["namespace"]) != req.Namespace ||
		stringValue(claimRef["uid"]) != pvcUID || stringValue(pvSpec["storageClassName"]) != project.ExchangeStorageClass ||
		stringValue(pvSpec["persistentVolumeReclaimPolicy"]) != "Retain" ||
		!containsString(pvSpec["accessModes"], "ReadWriteMany") ||
		stringValue(csi["driver"]) != "driver.longhorn.io" ||
		!strings.HasPrefix(pvName, "pvc-") || !strings.HasPrefix(handle, "pvc-") {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PV identity, CSI or retention is invalid")
	}
	if !validExchangeCapacity(pvSpec) {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap exchange PV capacity must be 10Gi")
	}
	if handle != "" && info.ExchangeVolumeHandle != "" && handle != info.ExchangeVolumeHandle {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PV handle disagrees with the binding evidence")
	}
	if info.ExchangePVCUID != "" && info.ExchangePVCUID != pvcUID {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap exchange PVC UID disagrees with the binding evidence")
	}
	// Verify one bootstrap container, exact image/args and exactly one PVC mount.
	if len(w.PodSpec.InitContainers) != 0 || len(w.PodSpec.EphemeralContainers) != 0 || len(w.PodSpec.Containers) != 1 {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must have one main container and no init/sidecar containers")
	}
	c := w.PodSpec.Containers[0]
	if c.Name != "bootstrap" || c.Image != h.ExchangeBootstrapImage || len(c.Command) != 0 {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap image, name or command is not the trusted configuration")
	}
	expectedArgs := []string{strconv.Itoa(int(info.ExchangeUID)), strconv.Itoa(int(info.ExchangeUID)), storageID, info.ExchangeClaim, info.Owner, pvcUID, handle, strconv.FormatInt(info.ExchangeGeneration, 10)}
	if !reflect.DeepEqual(c.Args, expectedArgs) {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap args do not match the bound volume evidence")
	}
	if len(c.Env) != 0 {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must not receive environment credentials")
	}
	if len(w.PodSpec.Volumes) != 1 {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must declare exactly one exchange volume")
	}
	vol := w.PodSpec.Volumes[0]
	volName := stringValue(vol["name"])
	pvcVol := mapOf(vol, "persistentVolumeClaim")
	if volName == "" || stringValue(pvcVol["claimName"]) != info.ExchangeClaim {
		return h.deny(resp, decision.CodeAccessDenied, "bootstrap volume must be exactly the owner exchange claim")
	}
	if len(c.VolumeMounts) != 1 || c.VolumeMounts[0].Name != volName || c.VolumeMounts[0].MountPath != "/bootstrap" ||
		c.VolumeMounts[0].ReadOnly || c.VolumeMounts[0].SubPath != "" || c.VolumeMounts[0].SubPathExpr != "" {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap may mount the exchange claim only at /bootstrap")
	}
	if !bootstrapSecurityOK(w, c, info.ExchangeUID) {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap must use the owner non-root UID and restricted security context")
	}
	if !bootstrapResourcesOK(c) {
		return h.deny(resp, decision.CodeSecurityRule, "bootstrap resources must match the controlled limits")
	}
	resp.AuditAnnotations = map[string]string{"lab.example/exchange-storage-id": storageID,
		"lab.example/exchange-bootstrap": "true", "lab.example/owner-id": info.Owner}
	return resp
}

func validExchangeCapacity(spec map[string]any) bool {
	v, ok := mapOf(spec, "resources")["requests"].(map[string]any)
	if !ok {
		v, _ = mapOf(spec, "resources")["requests"].(map[string]any)
	}
	// PVC uses resources.requests.storage; PV uses capacity.storage.
	for _, m := range []map[string]any{mapOf(mapOf(spec, "resources"), "requests"), mapOf(spec, "capacity")} {
		if q := stringValue(m["storage"]); q != "" {
			b, err := memoryBytes(q)
			return err == nil && b == 10<<30
		}
	}
	_ = v
	return false
}

func bootstrapSecurityOK(w *Workload, c Container, uid int64) bool {
	ps := w.PodSpec.SecurityContext
	cs := c.SecurityContext
	if ps == nil || cs == nil || ps.RunAsNonRoot == nil || !*ps.RunAsNonRoot ||
		ps.RunAsUser == nil || *ps.RunAsUser != uid || ps.RunAsGroup == nil || *ps.RunAsGroup != uid ||
		ps.FSGroup == nil || *ps.FSGroup != uid || cs.RunAsNonRoot == nil || !*cs.RunAsNonRoot ||
		cs.RunAsUser == nil || *cs.RunAsUser != uid || cs.RunAsGroup == nil || *cs.RunAsGroup != uid ||
		cs.AllowPrivilegeEscalation == nil || *cs.AllowPrivilegeEscalation || (cs.Privileged != nil && *cs.Privileged) ||
		cs.ReadOnlyRootFilesystem == nil || !*cs.ReadOnlyRootFilesystem || cs.Capabilities == nil || !dropAll(cs.Capabilities.Drop) {
		return false
	}
	return true
}

func exchangeResourcesOK(c Container, allowDAVBurst bool) bool {
	req, lim := c.Resources.Requests, c.Resources.Limits
	cpuR, e1 := cpuMillis(req["cpu"])
	memR, e2 := memoryBytes(req["memory"])
	ephR, e3 := memoryBytes(req["ephemeral-storage"])
	cpuL, e4 := cpuMillis(lim["cpu"])
	memL, e5 := memoryBytes(lim["memory"])
	ephL, e6 := memoryBytes(lim["ephemeral-storage"])
	// One management slot. Only the separately authorized DAV container
	// may use the higher limit. Its scheduling request is unchanged.
	return e1 == nil && e2 == nil && e3 == nil && e4 == nil && e5 == nil && e6 == nil &&
		cpuR == 100 && memR == 128<<20 && ephR == 64<<20 &&
		(cpuL == 250 || allowDAVBurst && cpuL == project.DAVBurstMilliCPU) &&
		memL == 256<<20 && ephL == 128<<20
}

func bootstrapResourcesOK(c Container) bool { return exchangeResourcesOK(c, false) }

func (h *Handler) reviewExchangePodDelete(ctx context.Context, req *admissionRequest, resp *admissionResponse) *admissionResponse {
	// AdmissionReview uses both JSON null and an omitted field for a DELETE
	// request's object. The old object is authoritative either way.
	obj, ok := decodeAdmissionObject(req.OldObject)
	if !ok {
		return h.deny(resp, decision.CodeAccessDenied, "exchange Pod deletion has no trusted old object")
	}
	labels := stringMap(mapOf(obj, "metadata")["labels"])
	isBootstrap := labels[project.DAVAppLabel] == project.ExchangeBootstrapAppValue
	isDAV := labels[project.DAVAppLabel] == project.DAVAppValue
	if !isBootstrap && !isDAV {
		return h.deny(resp, decision.CodeAccessDenied, "only controlled exchange Pod deletion is allowed here")
	}
	caller, _, err := h.classify(req.UserInfo)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, "only the controlled exchange publisher/controller may delete exchange Pods")
	}
	if isBootstrap {
		if caller != "exchange-publisher" && caller != "controller" {
			return h.deny(resp, decision.CodeAccessDenied, "bootstrap Pod deletion is reserved for the bootstrap publisher or controller")
		}
	} else if caller != "controller" {
		return h.deny(resp, decision.CodeAccessDenied, "DAV Pod deletion is reserved for its controller")
	}
	return resp
}

func dropAll(drop []string) bool {
	for _, d := range drop {
		if d == "ALL" {
			return true
		}
	}
	return false
}
