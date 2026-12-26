package admission

import (
	"context"
	"encoding/json"
	"fmt"
	"reflect"
	"regexp"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/exchangevolume"
	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
	"lab.example.org/lab-runtime/internal/project"
)

var exchangeImagePattern = regexp.MustCompile(`@sha256:[0-9a-f]{64}$`)

func isExchangeName(name string) bool { return strings.HasPrefix(name, "exchange-") }

func (h *Handler) reviewExchangeDAV(ctx context.Context, req *admissionRequest, resp *admissionResponse, w *Workload, info namespaceInfo, caller string) *admissionResponse {
	if caller != "exchange-dav-publisher" && caller != "controller" {
		return h.deny(resp, decision.CodeAccessDenied, "exchange DAV workloads are reserved for the independent DAV publisher or its controller chain")
	}
	if caller == "exchange-dav-publisher" && !h.exchangeDAVPublisherConfigured() {
		return h.deny(resp, decision.CodeAccessDenied, "exchange DAV publisher identity is not configured independently")
	}
	storageID := w.PodLabels[project.StorageIDLabel]
	if info.ProjectViewID != "" {
		return h.reviewProjectDAV(ctx, req, resp, w, info, caller)
	}
	if !binding.ValidID(storageID) || storageID != info.ExchangeStorageID {
		return h.deny(resp, decision.CodeAccessDenied, "DAV storage-id label does not match the current namespace binding")
	}
	if info.ExchangePhase != "ready" || info.ExchangeClaim != "exchange-"+storageID {
		return h.deny(resp, decision.CodeAccessDenied, "exchange is not ready for DAV")
	}
	if w.PodLabels[project.ExchangeGenerationLabel] != strconv.FormatInt(info.ExchangeGeneration, 10) {
		return h.deny(resp, decision.CodeAccessDenied, "DAV exchange generation label does not match")
	}
	if h.ExchangeDAVImage == "" || !trustedExchangeImage(h.ExchangeDAVImage) {
		return h.deny(resp, decision.CodePolicyUnavailable, "exchange DAV image is not configured with a trusted digest")
	}
	base, err := h.davBase(ctx, req, w, info)
	if err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}
	if err := h.verifyDAVTemplate(base, info, storageID); err != nil {
		return h.deny(resp, decision.CodeAccessDenied, err.Error())
	}
	if w.Kind == "Deployment" {
		if caller != "exchange-dav-publisher" {
			return h.deny(resp, decision.CodeAccessDenied, "only the independent DAV publisher may create a DAV Deployment")
		}
		if w.Name != "exchange-dav-"+storageID {
			return h.deny(resp, decision.CodeAccessDenied, "DAV Deployment must be named exchange-dav-<storage_id>")
		}
	} else if caller == "controller" {
		if err := h.verifyDAVOwner(ctx, w, storageID); err != nil {
			return h.deny(resp, decision.CodeAccessDenied, err.Error())
		}
	} else {
		return h.deny(resp, decision.CodeAccessDenied, "only a DAV Deployment may be created by the publisher")
	}
	claim := "exchange-" + storageID
	volumeName := ""
	volumeMatches := 0
	for _, volume := range w.PodSpec.Volumes {
		pvc, _ := volume["persistentVolumeClaim"].(map[string]any)
		claimName, _ := pvc["claimName"].(string)
		if claimName == claim {
			volumeMatches++
			volumeName, _ = volume["name"].(string)
		}
	}
	if volumeMatches != 1 {
		return h.deny(resp, decision.CodeAccessDenied, "DAV must declare exactly one owner exchange volume")
	}
	regularMounts, otherMounts := 0, 0
	for _, container := range w.PodSpec.Containers {
		for _, mount := range container.VolumeMounts {
			if mount.Name != volumeName && mount.MountPath == "/data" {
				return h.deny(resp, decision.CodeAccessDenied, "another volume may not replace /data")
			}
			if mount.Name != volumeName {
				continue
			}
			regularMounts++
			if mount.MountPath != "/data" || mount.ReadOnly {
				return h.deny(resp, decision.CodeAccessDenied, "DAV exchange volume must be read-write at /data")
			}
			if mount.SubPath != "files" || mount.SubPathExpr != "" {
				return h.deny(resp, decision.CodeAccessDenied, "DAV exchange volume must use subPath=files")
			}
		}
	}
	for _, group := range [][]Container{w.PodSpec.InitContainers, w.PodSpec.EphemeralContainers} {
		for _, container := range group {
			for _, mount := range container.VolumeMounts {
				if mount.Name == volumeName || mount.MountPath == "/data" {
					otherMounts++
				}
			}
		}
	}
	if regularMounts != 1 || otherMounts != 0 {
		return h.deny(resp, decision.CodeAccessDenied, "DAV exchange volume needs exactly one main-container mount")
	}
	constraints := decision.Constraints{VolumeClaims: []string{claim}, Exchange: &decision.ExchangeMount{
		StorageID: storageID, Claim: claim, PosixUID: info.ExchangeUID, CapacityBytes: binding.CapacityBytes,
		Generation: info.ExchangeGeneration, Phase: info.ExchangePhase,
	}}
	if len(w.PodSpec.InitContainers) != 0 {
		constraints.HomeClaim = info.HomeClaim
		constraints.HomeUID = info.ExchangeUID
		constraints.HomeGID = info.ExchangeUID
	}
	if violations := staticViolationsForRequest(req, w, constraints, info.Owner, ""); len(violations) > 0 {
		return h.denyViolations(resp, violations)
	}
	resp.AuditAnnotations = map[string]string{"lab.example/exchange-storage-id": storageID,
		"lab.example/exchange-dav": "true", "lab.example/owner-id": info.Owner}
	h.mu.Lock()
	h.allowed++
	h.mu.Unlock()
	return resp
}

func (h *Handler) exchangeDAVPublisherConfigured() bool {
	if h.ExchangeDAVPublisherNamespace == "" || h.ExchangeDAVPublisherServiceAccount == "" {
		return false
	}
	if h.ExchangeDAVPublisherNamespace == h.ExchangePublisherNamespace &&
		h.ExchangeDAVPublisherServiceAccount == h.ExchangePublisherServiceAccount {
		return false
	}
	return true
}

func (h *Handler) verifyDAVOwner(ctx context.Context, w *Workload, storageID string) error {
	ref, ok := controllerRef(w.OwnerRefs)
	if !ok {
		return fmt.Errorf("DAV controller workload has no trusted owner")
	}
	resource := map[string]string{"Deployment": "deployments", "ReplicaSet": "replicasets"}[ref.Kind]
	if resource == "" {
		return fmt.Errorf("DAV workload has unsupported owner kind %q", ref.Kind)
	}
	path := project.DeploymentResource
	if ref.Kind == "ReplicaSet" {
		path = project.ReplicaSetResource
	}
	parent, found, err := h.Client.GetObject(ctx, path, w.Namespace, ref.Name)
	if err != nil || !found {
		return fmt.Errorf("DAV owner cannot be verified")
	}
	labels := stringMap(mapOf(parent, "metadata")["labels"])
	if labels[project.DAVAppLabel] != project.DAVAppValue || labels[project.StorageIDLabel] != storageID {
		return fmt.Errorf("DAV owner labels do not match the exchange binding")
	}
	if ref.Kind == "ReplicaSet" {
		rs, _ := parseObject(&admissionRequest{Kind: groupVersionKind{Kind: "ReplicaSet"}, Object: mustJSON(parent), Namespace: w.Namespace, Operation: "UPDATE"})
		if rs == nil {
			return fmt.Errorf("DAV ReplicaSet owner cannot be parsed")
		}
		next, ok := controllerRef(rs.OwnerRefs)
		if !ok || next.Kind != "Deployment" {
			return fmt.Errorf("DAV ReplicaSet must be owned by a DAV Deployment")
		}
		dep, found, err := h.Client.GetObject(ctx, project.DeploymentResource, w.Namespace, next.Name)
		if err != nil || !found {
			return fmt.Errorf("DAV Deployment owner cannot be verified")
		}
		dl := stringMap(mapOf(dep, "metadata")["labels"])
		if dl[project.DAVAppLabel] != project.DAVAppValue || dl[project.StorageIDLabel] != storageID {
			return fmt.Errorf("DAV Deployment owner labels do not match")
		}
	}
	return nil
}

func mustJSON(obj map[string]any) json.RawMessage { b, _ := json.Marshal(obj); return b }

// reviewExchangeVolume identifies exchange objects by dedicated class,
// claimRef and exact names. Dynamic PVs named pvc-<uuid> must not be skipped;
// ordinary home volumes and the wider longhorn-system service-account family
// must not be blocked or trusted.
func decodeAdmissionObject(raw json.RawMessage) (map[string]any, bool) {
	trimmed := strings.TrimSpace(string(raw))
	if trimmed == "" || trimmed == "null" {
		return nil, false
	}
	obj := map[string]any{}
	if err := json.Unmarshal([]byte(trimmed), &obj); err != nil || obj == nil {
		return nil, false
	}
	return obj, true
}

func exchangeVolumeCandidate(kind string, obj map[string]any) bool {
	if obj == nil {
		return false
	}
	meta := mapOf(obj, "metadata")
	name := stringValue(meta["name"])
	spec := mapOf(obj, "spec")
	class := stringValue(spec["storageClassName"])
	if kind == "PersistentVolumeClaim" {
		return exchangeName(name) || class == project.ExchangeStorageClass
	}
	if kind == "PersistentVolume" {
		claimName := stringValue(mapOf(spec, "claimRef")["name"])
		return class == project.ExchangeStorageClass || exchangeName(claimName) || exchangeName(name)
	}
	return false
}

func exchangeFilesystemClaim(spec map[string]any) bool {
	return spec["storageClassName"] == project.ExchangeStorageClass &&
		containsString(spec["accessModes"], "ReadWriteMany") &&
		(spec["volumeMode"] == nil || spec["volumeMode"] == "Filesystem") &&
		spec["dataSource"] == nil && spec["dataSourceRef"] == nil && spec["selector"] == nil
}

func exchangePVIdentityValid(spec map[string]any, name, claimNS, claimName string) error {
	if !strings.HasPrefix(name, "pvc-") || !exchangeName(claimName) {
		return fmt.Errorf("exchange PV must be a dynamic pvc-* volume for exchange-<storage_id>")
	}
	claimRef := mapOf(spec, "claimRef")
	if stringValue(claimRef["name"]) != claimName || stringValue(claimRef["namespace"]) != claimNS {
		return fmt.Errorf("exchange PV claimRef does not match the exchange claim")
	}
	csi := mapOf(spec, "csi")
	handle := stringValue(csi["volumeHandle"])
	if stringValue(spec["storageClassName"]) != project.ExchangeStorageClass ||
		stringValue(spec["persistentVolumeReclaimPolicy"]) != "Retain" ||
		!containsString(spec["accessModes"], "ReadWriteMany") ||
		stringValue(csi["driver"]) != "driver.longhorn.io" || !strings.HasPrefix(handle, "pvc-") ||
		!exchangevolume.ValidVolumeCapacity(spec) {
		return fmt.Errorf("exchange PV must be Retain RWX Longhorn CSI with a pvc-* handle and 10Gi")
	}
	return nil
}

func cloneSpecWithoutVolumeName(spec map[string]any) map[string]any {
	out := make(map[string]any, len(spec))
	for k, v := range spec {
		if k != "volumeName" {
			out[k] = v
		}
	}
	return out
}

func exchangePVCBindingUpdate(oldObj, newObj map[string]any, info namespaceInfo) error {
	oldMeta, newMeta := mapOf(oldObj, "metadata"), mapOf(newObj, "metadata")
	if stringValue(oldMeta["name"]) == "" || stringValue(oldMeta["name"]) != stringValue(newMeta["name"]) ||
		stringValue(oldMeta["namespace"]) != stringValue(newMeta["namespace"]) {
		return fmt.Errorf("exchange claim name/namespace changed")
	}
	oldUID, newUID := stringValue(oldMeta["uid"]), stringValue(newMeta["uid"])
	if oldUID == "" || newUID == "" || oldUID != newUID {
		return fmt.Errorf("exchange claim UID changed")
	}
	if info.ExchangePVCUID != "" && newUID != info.ExchangePVCUID {
		return fmt.Errorf("exchange claim UID disagrees with the bound evidence")
	}
	if err := validateExchangePVCIdentity(stringMap(oldMeta["labels"]), stringMap(oldMeta["annotations"]), info.Owner, strings.TrimPrefix(stringValue(newMeta["name"]), "exchange-"), info.ExchangeGeneration); err != nil {
		return fmt.Errorf("previous exchange claim metadata: %w", err)
	}
	oldSpec, newSpec := mapOf(oldObj, "spec"), mapOf(newObj, "spec")
	oldVN, newVN := stringValue(oldSpec["volumeName"]), stringValue(newSpec["volumeName"])
	if oldVN != "" && newVN != oldVN {
		return fmt.Errorf("exchange claim bound volume changed")
	}
	if oldVN == "" && newVN != "" {
		if !strings.HasPrefix(newVN, "pvc-") {
			return fmt.Errorf("exchange claim bound volume is not pvc-*")
		}
		if info.ExchangeVolumeHandle != "" && newVN != info.ExchangeVolumeHandle {
			return fmt.Errorf("exchange claim bound volume disagrees with handle evidence")
		}
	}
	if !reflect.DeepEqual(cloneSpecWithoutVolumeName(oldSpec), cloneSpecWithoutVolumeName(newSpec)) {
		return fmt.Errorf("exchange claim spec changed outside binding metadata")
	}
	return nil
}

func exchangePVTransition(oldObj, newObj map[string]any) error {
	oldMeta, newMeta := mapOf(oldObj, "metadata"), mapOf(newObj, "metadata")
	if stringValue(oldMeta["name"]) != stringValue(newMeta["name"]) || stringValue(oldMeta["name"]) == "" {
		return fmt.Errorf("exchange PV name changed")
	}
	if oldUID, newUID := stringValue(oldMeta["uid"]), stringValue(newMeta["uid"]); oldUID != "" && newUID != "" && oldUID != newUID {
		return fmt.Errorf("exchange PV UID changed")
	}
	oldSpec, newSpec := mapOf(oldObj, "spec"), mapOf(newObj, "spec")
	oldRef, newRef := mapOf(oldSpec, "claimRef"), mapOf(newSpec, "claimRef")
	for _, key := range []string{"name", "namespace", "uid"} {
		oldV, newV := stringValue(oldRef[key]), stringValue(newRef[key])
		if oldV != "" && newV != oldV {
			return fmt.Errorf("exchange PV claimRef.%s changed", key)
		}
		if key == "uid" && oldV == "" && newV == "" {
			return fmt.Errorf("exchange PV claimRef.uid is missing")
		}
	}
	oldCSI, newCSI := mapOf(oldSpec, "csi"), mapOf(newSpec, "csi")
	if stringValue(oldCSI["volumeHandle"]) != stringValue(newCSI["volumeHandle"]) ||
		stringValue(oldSpec["storageClassName"]) != stringValue(newSpec["storageClassName"]) ||
		stringValue(oldSpec["persistentVolumeReclaimPolicy"]) != stringValue(newSpec["persistentVolumeReclaimPolicy"]) ||
		!reflect.DeepEqual(oldSpec["accessModes"], newSpec["accessModes"]) ||
		!reflect.DeepEqual(oldSpec["capacity"], newSpec["capacity"]) {
		return fmt.Errorf("exchange PV binding evidence changed")
	}
	return nil
}

func (h *Handler) reviewExchangeVolume(ctx context.Context, req *admissionRequest, resp *admissionResponse) *admissionResponse {
	newObj, hasNew := decodeAdmissionObject(req.Object)
	oldObj, hasOld := decodeAdmissionObject(req.OldObject)
	kind := req.Kind.Kind
	isPVC := kind == "PersistentVolumeClaim"
	isPV := kind == "PersistentVolume"
	if !isPVC && !isPV {
		return resp
	}
	newIs := hasNew && exchangeVolumeCandidate(kind, newObj)
	oldIs := hasOld && exchangeVolumeCandidate(kind, oldObj)
	// An UPDATE that moves an exchange object out of the dedicated class/claim
	// must not slip through merely because the old object matched the webhook.
	if req.Operation == "UPDATE" && hasOld && oldIs != newIs {
		return h.deny(resp, decision.CodeAccessDenied, "exchange volume class/claim transition is not allowed")
	}
	if req.Operation == "DELETE" {
		if !oldIs && !newIs {
			return resp
		}
		if !oldIs {
			return h.deny(resp, decision.CodeAccessDenied, "exchange volume delete has no trusted old object")
		}
	} else if !newIs {
		return resp
	}
	obj := newObj
	if req.Operation == "DELETE" {
		obj = oldObj
	} else if !hasNew {
		return h.deny(resp, decision.CodeSecurityRule, "exchange volume request has no new object")
	}
	meta := mapOf(obj, "metadata")
	name := stringValue(meta["name"])
	spec := mapOf(obj, "spec")
	claimRef := mapOf(spec, "claimRef")
	claimName := stringValue(claimRef["name"])
	claimNS := stringValue(claimRef["namespace"])
	caller, _, callerErr := h.classify(req.UserInfo)
	trustedController := isTrustedExchangeController(req.UserInfo.Username)
	provisioner := h.isExchangeProvisioner(req.UserInfo.Username)

	if isPVC {
		storageID := strings.TrimPrefix(name, "exchange-")
		if !exchangeName(name) {
			return h.deny(resp, decision.CodeSecurityRule, "exchange claim must be named exchange-<storage_id>")
		}
		info, managed, err := h.namespaceInfo(ctx, req.Namespace)
		if err != nil || !managed {
			return h.deny(resp, decision.CodeAccessDenied, "exchange claim namespace is not managed")
		}
		if info.ExchangeStorageID != storageID || info.ExchangeClaim != name {
			return h.deny(resp, decision.CodeAccessDenied, "exchange claim does not match the namespace binding")
		}
		if err := validateExchangePVCIdentity(stringMap(meta["labels"]), stringMap(meta["annotations"]), info.Owner, storageID, info.ExchangeGeneration); err != nil {
			return h.deny(resp, decision.CodeAccessDenied, "exchange claim metadata: "+err.Error())
		}
		if !exchangeFilesystemClaim(spec) {
			return h.deny(resp, decision.CodeSecurityRule, "exchange claim must be the Longhorn RWX Filesystem class")
		}
		if !exchangevolume.ValidClaimCapacity(spec) {
			return h.deny(resp, decision.CodeSecurityRule, "exchange claim must request exactly 10Gi")
		}
		switch req.Operation {
		case "CREATE":
			if info.ExchangePhase != "pending" {
				return h.deny(resp, decision.CodeAccessDenied, "exchange claim can only be created while pending")
			}
			if callerErr != nil || caller != "exchange-publisher" {
				return h.deny(resp, decision.CodeAccessDenied, "exchange volumes are reserved for the controlled storage publisher")
			}
			if info.ExchangePVCUID != "" || info.ExchangeVolumeHandle != "" {
				return h.deny(resp, decision.CodeAccessDenied, "exchange claim has stale PVC/handle evidence; same-name recreation is forbidden")
			}
			return resp
		case "UPDATE":
			if !trustedController {
				return h.deny(resp, decision.CodeAccessDenied, "exchange claim updates are reserved for trusted cluster controllers")
			}
			if info.ExchangePhase != "pending" && info.ExchangePhase != "ready" {
				return h.deny(resp, decision.CodeAccessDenied, "exchange claim updates are not allowed while revoked or unbound")
			}
			if !hasOld || !hasNew || !oldIs {
				return h.deny(resp, decision.CodeAccessDenied, "exchange claim update requires both old and new objects")
			}
			if err := validateExchangePVCIdentity(stringMap(mapOf(oldObj, "metadata")["labels"]), stringMap(mapOf(oldObj, "metadata")["annotations"]), info.Owner, storageID, info.ExchangeGeneration); err != nil {
				return h.deny(resp, decision.CodeAccessDenied, "previous exchange claim metadata: "+err.Error())
			}
			if err := exchangePVCBindingUpdate(oldObj, newObj, info); err != nil {
				return h.deny(resp, decision.CodeAccessDenied, err.Error())
			}
			return resp
		case "DELETE":
			if !trustedController {
				return h.deny(resp, decision.CodeAccessDenied, "exchange claim deletes are reserved for trusted cluster controllers")
			}
			return resp
		default:
			return h.deny(resp, decision.CodeAccessDenied, "unsupported exchange claim operation")
		}
	}
	if !isPV {
		return h.deny(resp, decision.CodeSecurityRule, "unsupported exchange volume kind")
	}
	reporting := h.isVolumeReporter(req.UserInfo.Username)
	if reporting && !schedulingReportOnly(req, oldObj, newObj) {
		return h.deny(resp, decision.CodeAccessDenied, "volume manager may only report scheduling on a bound exchange PV")
	}
	switch req.Operation {
	case "CREATE":
		if !provisioner {
			return h.deny(resp, decision.CodeAccessDenied, "exchange PVs may only be created by the configured Longhorn CSI provisioner")
		}
	case "UPDATE":
		if !reporting && !trustedController && !provisioner {
			return h.deny(resp, decision.CodeAccessDenied, "exchange PV updates are reserved for trusted controllers or the configured Longhorn CSI provisioner")
		}
		if !hasOld || !hasNew || !oldIs {
			return h.deny(resp, decision.CodeAccessDenied, "exchange PV update requires both old and new objects")
		}
	case "DELETE":
		if !trustedController && !provisioner {
			return h.deny(resp, decision.CodeAccessDenied, "exchange PV deletes are reserved for trusted controllers or the configured Longhorn CSI provisioner")
		}
	default:
		return h.deny(resp, decision.CodeAccessDenied, "unsupported exchange PV operation")
	}
	if err := exchangePVIdentityValid(spec, name, claimNS, claimName); err != nil {
		return h.deny(resp, decision.CodeSecurityRule, err.Error())
	}
	info, managed, err := h.namespaceInfo(ctx, claimNS)
	if err != nil || !managed {
		return h.deny(resp, decision.CodeAccessDenied, "exchange PV claim namespace is not managed")
	}
	storageID := strings.TrimPrefix(claimName, "exchange-")
	if info.ExchangeStorageID != storageID || info.ExchangeClaim != claimName {
		return h.deny(resp, decision.CodeAccessDenied, "exchange PV claim does not match the namespace binding")
	}
	if req.Operation != "CREATE" && req.Operation != "UPDATE" {
		return resp
	}
	if h.Client == nil {
		return h.deny(resp, decision.CodePolicyUnavailable, "exchange PV cannot verify the bound PVC")
	}
	pvc, found, err := h.Client.GetObject(ctx, project.PVClaimResource, claimNS, claimName)
	if err != nil || !found {
		return h.deny(resp, decision.CodeAccessDenied, "exchange PV cannot verify the actual PVC")
	}
	pvcMeta := mapOf(pvc, "metadata")
	pvcUID := stringValue(pvcMeta["uid"])
	if pvcUID == "" || stringValue(claimRef["uid"]) != pvcUID {
		return h.deny(resp, decision.CodeAccessDenied, "exchange PV claimRef.uid does not match the actual PVC UID")
	}
	if reporting {
		if !reportMatchesClaim(info, obj, pvc) {
			return h.deny(resp, decision.CodeAccessDenied, "volume condition does not match a confirmed exchange disk")
		}
		resp.AuditAnnotations = map[string]string{"lab.example/exchange-scheduling-report": "allowed"}
		return resp
	}
	if err := validateExchangePVCIdentity(stringMap(pvcMeta["labels"]), stringMap(pvcMeta["annotations"]), info.Owner, storageID, info.ExchangeGeneration); err != nil {
		return h.deny(resp, decision.CodeAccessDenied, "exchange PV PVC metadata: "+err.Error())
	}
	if req.Operation == "UPDATE" {
		if info.ExchangePhase != "pending" && info.ExchangePhase != "ready" {
			return h.deny(resp, decision.CodeAccessDenied, "exchange PV updates are not allowed while revoked or unbound")
		}
		if err := exchangePVIdentityValid(mapOf(oldObj, "spec"), stringValue(mapOf(oldObj, "metadata")["name"]), stringValue(mapOf(mapOf(oldObj, "spec"), "claimRef")["namespace"]), stringValue(mapOf(mapOf(oldObj, "spec"), "claimRef")["name"])); err != nil {
			return h.deny(resp, decision.CodeAccessDenied, "previous exchange PV identity: "+err.Error())
		}
		if err := exchangePVTransition(oldObj, obj); err != nil {
			return h.deny(resp, decision.CodeAccessDenied, err.Error())
		}
	}
	if req.Operation == "CREATE" && info.ExchangePhase != "pending" {
		return h.deny(resp, decision.CodeAccessDenied, "exchange PV claim is not pending")
	}
	return resp
}

func validateExchangePVCIdentity(labels, annotations map[string]string, owner, storageID string, generation int64) error {
	if labels[project.OwnerIDLabel] != owner {
		return fmt.Errorf("exchange PVC owner misconfigured")
	}
	if annotations[project.ExchangeEnabledAnno] != "true" {
		return fmt.Errorf("exchange PVC is not enabled")
	}
	if annotations[project.StorageIDLabel] != storageID || annotations[project.ExchangeStorageAnno] != storageID {
		return fmt.Errorf("exchange PVC storage-id annotations differ")
	}
	if annotations[project.BootstrapGenerationLabel] != strconv.FormatInt(generation, 10) {
		return fmt.Errorf("exchange PVC generation is stale")
	}
	return nil
}

func trustedExchangeImage(image string) bool {
	return exchangeImagePattern.MatchString(image)
}

func exchangeName(name string) bool {
	if !strings.HasPrefix(name, "exchange-") {
		return false
	}
	return binding.ValidID(strings.TrimPrefix(name, "exchange-"))
}

func (h *Handler) verifyDAVTemplate(w *Workload, info namespaceInfo, storageID string) error {
	if len(w.PodSpec.InitContainers) != 0 || len(w.PodSpec.EphemeralContainers) != 0 || len(w.PodSpec.Containers) != 1 {
		return fmt.Errorf("DAV must have one main container and no sidecars/init containers")
	}
	c := w.PodSpec.Containers[0]
	if c.Name != "dav" || c.Image != h.ExchangeDAVImage || len(c.Command) != 0 {
		return fmt.Errorf("DAV image, name or command is not the trusted configuration")
	}
	if !exchangeResourcesOK(c, true) {
		return fmt.Errorf("DAV requires 100m/128Mi with 250m or one CPU and 256Mi limits")
	}
	expectedArgs := []string{"--listen=:8443", "--data-dir=/data", "--auth-file=/run/exchange/auth/auth.json",
		"--tls-cert=/run/exchange/tls/tls.crt", "--tls-key=/run/exchange/tls/tls.key",
		"--expected-uid=" + strconv.FormatInt(info.ExchangeUID, 10), "--expected-fstype=nfs4",
		"--expected-source=" + info.ExchangeVolumeHandle}
	if len(c.Args) != len(expectedArgs) {
		return fmt.Errorf("DAV args are not the trusted template")
	}
	for i := range expectedArgs {
		if c.Args[i] != expectedArgs[i] {
			return fmt.Errorf("DAV args are not the trusted template")
		}
	}
	if info.ExchangeVolumeHandle == "" || info.ExchangePVCUID == "" {
		return fmt.Errorf("DAV volume handle evidence is missing")
	}
	if w.PodSpec.AutomountServiceAccountToken == nil || *w.PodSpec.AutomountServiceAccountToken ||
		w.PodSpec.EnableServiceLinks == nil || *w.PodSpec.EnableServiceLinks ||
		w.PodSpec.NodeName != "" || w.PodSpec.NodeSelector["lab.example/role"] != "compute" ||
		w.PodSpec.HostNetwork || w.PodSpec.HostPID || w.PodSpec.HostIPC {
		return fmt.Errorf("DAV Pod scheduling or service-account isolation is invalid")
	}
	ps := w.PodSpec.SecurityContext
	cs := c.SecurityContext
	uid := info.ExchangeUID
	if ps == nil || cs == nil || ps.RunAsNonRoot == nil || !*ps.RunAsNonRoot ||
		ps.RunAsUser == nil || *ps.RunAsUser != uid || ps.RunAsGroup == nil || *ps.RunAsGroup != uid || ps.FSGroup == nil || *ps.FSGroup != uid {
		return fmt.Errorf("DAV must use the owner non-root UID and restricted security context")
	}
	// Kubernetes inherits an unset container runAsUser/runAsGroup/runAsNonRoot
	// from the pod security context. Explicit conflicts are denied; explicit
	// redundant values are accepted only when they equal the bound identity.
	if cs.RunAsUser != nil && *cs.RunAsUser != uid || cs.RunAsGroup != nil && *cs.RunAsGroup != uid {
		return fmt.Errorf("DAV container explicit UID/GID conflicts with the binding")
	}
	if cs.RunAsNonRoot != nil && !*cs.RunAsNonRoot {
		return fmt.Errorf("DAV container runAsNonRoot conflicts with the binding")
	}
	if cs.AllowPrivilegeEscalation == nil || *cs.AllowPrivilegeEscalation || (cs.Privileged != nil && *cs.Privileged) ||
		cs.ReadOnlyRootFilesystem == nil || !*cs.ReadOnlyRootFilesystem {
		return fmt.Errorf("DAV must use the owner non-root UID and restricted security context")
	}
	if len(w.PodSpec.Volumes) != 3 {
		return fmt.Errorf("DAV must declare exactly exchange, auth and tls volumes")
	}
	wantVolumes := map[string]string{"exchange": info.ExchangeClaim,
		"auth": "exchange-dav-auth-" + storageID, "tls": "exchange-dav-tls-" + storageID}
	for _, v := range w.PodSpec.Volumes {
		n := stringValue(v["name"])
		expected, ok := wantVolumes[n]
		if !ok {
			return fmt.Errorf("DAV has an unexpected volume %q", n)
		}
		if n == "exchange" {
			if stringValue(mapOf(v, "persistentVolumeClaim")["claimName"]) != expected {
				return fmt.Errorf("DAV exchange volume claim does not match")
			}
		} else {
			if stringValue(mapOf(v, "secret")["secretName"]) != expected {
				return fmt.Errorf("DAV secret volume does not match this storage")
			}
			if _, host := v["hostPath"]; host {
				return fmt.Errorf("DAV cannot use hostPath")
			}
		}
	}
	if len(c.VolumeMounts) != 3 {
		return fmt.Errorf("DAV must mount exactly exchange, auth and tls")
	}
	wantMounts := map[string]struct {
		path string
		ro   bool
		sub  string
	}{
		"exchange": {"/data", false, "files"}, "auth": {"/run/exchange/auth", true, ""}, "tls": {"/run/exchange/tls", true, ""},
	}
	for _, m := range c.VolumeMounts {
		wm, ok := wantMounts[m.Name]
		if !ok {
			return fmt.Errorf("DAV has an unexpected mount %q", m.Name)
		}
		if m.MountPath != wm.path || m.ReadOnly != wm.ro || m.SubPath != wm.sub || m.SubPathExpr != "" {
			return fmt.Errorf("DAV mount %q is not the trusted path/mode", m.Name)
		}
	}
	if w.Kind == "Deployment" {
		if w.Replicas == nil || *w.Replicas != 1 || w.Strategy != "Recreate" {
			return fmt.Errorf("DAV Deployment must have one replica and Recreate strategy")
		}
	}
	return nil
}

func stringValue(v any) string { s, _ := v.(string); return s }
