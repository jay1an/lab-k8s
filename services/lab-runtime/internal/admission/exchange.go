package admission

import (
	"context"
	"encoding/json"
	"fmt"
	"regexp"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

var exchangeIDPattern = regexp.MustCompile(`^[0-9a-f]{32}$`)

func isExchangeName(name string) bool { return strings.HasPrefix(name, "exchange-") }

func (h *Handler) reviewExchangeDAV(ctx context.Context, req *admissionRequest, resp *admissionResponse, w *Workload, info namespaceInfo, caller string) *admissionResponse {
	if caller != "exchange-publisher" && caller != "runtime" && caller != "controller" {
		return h.deny(resp, decision.CodeAccessDenied, "exchange DAV workloads are reserved for the controlled publisher")
	}
	storageID := w.PodLabels[project.StorageIDLabel]
	if !exchangeIDPattern.MatchString(storageID) || storageID != info.ExchangeStorageID {
		return h.deny(resp, decision.CodeAccessDenied, "DAV storage-id label does not match the current namespace binding")
	}
	if info.ExchangePhase != "ready" || info.ExchangeClaim != "exchange-"+storageID {
		return h.deny(resp, decision.CodeAccessDenied, "exchange is not ready for DAV")
	}
	if w.PodLabels[project.ExchangeGenerationLabel] != strconv.FormatInt(info.ExchangeGeneration, 10) {
		return h.deny(resp, decision.CodeAccessDenied, "DAV exchange generation label does not match")
	}
	if w.Kind == "Deployment" {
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
		StorageID: storageID, Claim: claim, PosixUID: info.ExchangeUID, CapacityBytes: 10 << 30,
		Generation: info.ExchangeGeneration, Phase: info.ExchangePhase,
	}}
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

// reviewExchangeVolume restricts creation of exchange PVC/PV objects to the
// controlled storage publisher. Non-exchange claims keep legacy behaviour.
func (h *Handler) reviewExchangeVolume(ctx context.Context, req *admissionRequest, resp *admissionResponse) *admissionResponse {
	obj := map[string]any{}
	if len(req.Object) > 0 {
		_ = json.Unmarshal(req.Object, &obj)
	}
	meta := mapOf(obj, "metadata")
	name := stringValue(meta["name"])
	if !isExchangeName(name) {
		return resp
	}
	caller, _, err := h.classify(req.UserInfo)
	if err != nil || (caller != "exchange-publisher" && caller != "runtime") {
		// Longhorn's dynamic provisioner creates the PV after the controlled
		// PVC; it is a trusted storage subsystem, not a workspace identity.
		if req.Kind.Kind == "PersistentVolume" && strings.HasPrefix(req.UserInfo.Username, "system:serviceaccount:longhorn-system:") {
			caller = "longhorn-provisioner"
		} else {
			return h.deny(resp, decision.CodeAccessDenied, "exchange volumes are reserved for the controlled storage publisher")
		}
	}
	if req.Kind.Kind == "PersistentVolumeClaim" {
		info, managed, err := h.namespaceInfo(ctx, req.Namespace)
		if err != nil || !managed {
			return h.deny(resp, decision.CodeAccessDenied, "exchange claim namespace is not managed")
		}
		spec := mapOf(obj, "spec")
		if spec["storageClassName"] != project.ExchangeStorageClass || !containsString(spec["accessModes"], "ReadWriteMany") {
			return h.deny(resp, decision.CodeSecurityRule, "exchange claim must be the Longhorn RWX class")
		}
		owner := stringValue(stringMap(meta["labels"])[project.OwnerIDLabel])
		if owner != "" && owner != info.Owner {
			return h.deny(resp, decision.CodeAccessDenied, "exchange claim owner mismatch")
		}
		return resp
	}
	spec := mapOf(obj, "spec")
	if spec["storageClassName"] != project.ExchangeStorageClass || spec["persistentVolumeReclaimPolicy"] != "Retain" ||
		!containsString(spec["accessModes"], "ReadWriteMany") {
		return h.deny(resp, decision.CodeSecurityRule, "exchange PV must be Retain RWX Longhorn")
	}
	csi := mapOf(spec, "csi")
	if stringValue(csi["driver"]) != "driver.longhorn.io" || stringValue(csi["volumeHandle"]) == "" {
		return h.deny(resp, decision.CodeSecurityRule, "exchange PV must carry a Longhorn CSI handle")
	}
	return resp
}

func stringValue(v any) string { s, _ := v.(string); return s }
