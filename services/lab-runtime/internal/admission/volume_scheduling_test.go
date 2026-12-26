package admission

import (
	"context"
	"encoding/json"
	"strconv"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

const (
	managerUser    = "system:serviceaccount:longhorn-system:longhorn-service-account"
	volumeClaimUID = "00000000-0000-0000-0000-000000000065"
	volumeName     = "pvc-" + volumeClaimUID
)

func schedulingFixture(t *testing.T, phase string, generation int64) (*Handler, *admissionRequest) {
	t.Helper()
	server, ns := newFakeAPI(t)
	t.Cleanup(server.Close)
	a := mapOf(mapOf(ns, "metadata"), "annotations")
	a[project.ExchangePhaseAnno] = phase
	a[project.ExchangeGenerationAnno] = strconv.FormatInt(generation, 10)
	a[project.ExchangePVCUIDAnno] = volumeClaimUID
	a[project.ExchangeVolumeHandleAnno] = volumeName
	if phase == "revoked" {
		mapOf(mapOf(ns, "metadata"), "labels")[project.SuspendedLabel] = "true"
	}
	h := &Handler{Client: mustR50Client(t, server.URL)}
	pv, found, err := h.Client.GetObject(context.Background(), project.PVResource, "", volumeName)
	if err != nil || !found {
		t.Fatal("missing exchange test PV")
	}
	pv["apiVersion"], pv["kind"] = "v1", "PersistentVolume"
	pv["status"] = map[string]any{"phase": "Bound"}
	meta := mapOf(pv, "metadata")
	meta["uid"] = "933fe585-c02a-4db1-88dd-2c386d7f15e5"
	meta["resourceVersion"] = "4711"
	meta["annotations"] = map[string]any{"pv.kubernetes.io/provisioned-by": "driver.longhorn.io"}
	return h, schedulingRequest(t, pv)
}

func schedulingRequest(t *testing.T, pv map[string]any) *admissionRequest {
	t.Helper()
	after := cloneMap(pv)
	meta := mapOf(after, "metadata")
	ann := mapOf(meta, "annotations")
	ann[schedulingError] = ""
	meta["annotations"] = ann
	meta["managedFields"] = []any{map[string]any{"manager": "longhorn-manager", "operation": "Update"}}
	return &admissionRequest{
		Kind:     groupVersionKind{Version: "v1", Kind: "PersistentVolume"},
		Resource: groupVersionResource{Version: "v1", Resource: "persistentvolumes"},
		UserInfo: userInfo{Username: managerUser}, Operation: "UPDATE", Name: stringValue(meta["name"]),
		Object: encodePV(t, after), OldObject: encodePV(t, pv),
	}
}

func encodePV(t *testing.T, obj map[string]any) []byte {
	t.Helper()
	raw, err := json.Marshal(obj)
	if err != nil {
		t.Fatal("invalid PV fixture")
	}
	return raw
}

func TestSchedulingReportBoundToOriginalClaim(t *testing.T) {
	for _, tc := range []struct {
		phase      string
		generation int64
		ok         bool
	}{
		{"pending", 1, false}, {"ready", 1, true}, {"ready", 2, false},
		{"revoked", 1, false}, {"revoked", 2, true}, {"revoked", 4, true},
	} {
		h, req := schedulingFixture(t, tc.phase, tc.generation)
		resp := h.Review(context.Background(), req)
		if resp.Allowed != tc.ok || (resp.AuditAnnotations["lab.example/exchange-scheduling-report"] == "allowed") != tc.ok {
			t.Errorf("%s generation %d: report decision %t, want %t", tc.phase, tc.generation, resp.Allowed, tc.ok)
		}
	}
}

func TestSchedulingReportRejectsUnrelatedChanges(t *testing.T) {
	for _, phase := range []string{"ready", "revoked"} {
		t.Run(phase, func(t *testing.T) {
			generation := int64(1)
			if phase == "revoked" {
				generation++
			}
			h, original := schedulingFixture(t, phase, generation)
			for label, change := range map[string]func(map[string]any){
				"capacity": func(o map[string]any) { mapOf(mapOf(o, "spec"), "capacity")["storage"] = "1Gi" },
				"CSI": func(o map[string]any) {
					mapOf(mapOf(o, "spec"), "csi")["volumeAttributes"] = map[string]any{"x": "test"}
				},
				"claim":       func(o map[string]any) { mapOf(mapOf(o, "spec"), "claimRef")["uid"] = "another" },
				"retention":   func(o map[string]any) { mapOf(o, "spec")["persistentVolumeReclaimPolicy"] = "Delete" },
				"annotations": func(o map[string]any) { mapOf(mapOf(o, "metadata"), "annotations")["unrelated"] = "test" },
				"labels":      func(o map[string]any) { mapOf(o, "metadata")["labels"] = map[string]any{"test": "x"} },
				"finalizers":  func(o map[string]any) { mapOf(o, "metadata")["finalizers"] = []any{"test"} },
				"status":      func(o map[string]any) { mapOf(o, "status")["phase"] = "Released" },
				"deleted":     func(o map[string]any) { mapOf(o, "metadata")["deletionTimestamp"] = "2026-12-26T12:00:00Z" },
				"removed":     func(o map[string]any) { delete(mapOf(mapOf(o, "metadata"), "annotations"), schedulingError) },
				"non-string":  func(o map[string]any) { mapOf(mapOf(o, "metadata"), "annotations")[schedulingError] = false },
			} {
				req := *original
				obj, _ := decodeAdmissionObject(req.Object)
				change(obj)
				req.Object = encodePV(t, obj)
				if h.Review(context.Background(), &req).Allowed {
					t.Errorf("allowed %s mutation", label)
				}
			}
			for label, change := range map[string]func(*admissionRequest){
				"missing old": func(r *admissionRequest) { r.OldObject = nil },
				"foreign manager": func(r *admissionRequest) {
					r.UserInfo.Username = "system:serviceaccount:lab-test:longhorn-service-account"
				},
				"another actor":  func(r *admissionRequest) { r.UserInfo.Username = "system:serviceaccount:longhorn-system:other" },
				"create":         func(r *admissionRequest) { r.Operation = "CREATE"; r.OldObject = nil },
				"delete":         func(r *admissionRequest) { r.Operation = "DELETE"; r.Object = nil },
				"wrong endpoint": func(r *admissionRequest) { r.Resource.Resource = "persistentvolumeclaims" },
				"different name": func(r *admissionRequest) { r.Name = "another" },
				"unchanged":      func(r *admissionRequest) { r.OldObject = r.Object },
			} {
				req := *original
				change(&req)
				if h.Review(context.Background(), &req).Allowed {
					t.Errorf("allowed %s", label)
				}
			}
		})
	}
}

func TestSchedulingReporterHasNoClaimRole(t *testing.T) {
	h, req := schedulingFixture(t, "ready", 1)
	claim := r50PVC()
	req.Kind.Kind = "PersistentVolumeClaim"
	req.Resource.Resource = "persistentvolumeclaims"
	req.Namespace = testNamespace
	req.Name = "exchange-" + r50ID
	req.OldObject = encodePV(t, claim)
	mapOf(mapOf(claim, "metadata"), "annotations")[schedulingError] = ""
	req.Object = encodePV(t, claim)
	if h.Review(context.Background(), req).Allowed {
		t.Fatal("manager changed an exchange claim")
	}
}

func TestSchedulingReportRequiresUnchangedDiskIdentity(t *testing.T) {
	h, req := schedulingFixture(t, "ready", 1)
	info, managed, err := h.namespaceInfo(context.Background(), testNamespace)
	if err != nil || !managed {
		t.Fatal("invalid namespace fixture")
	}
	pv, _ := decodeAdmissionObject(req.OldObject)
	claim := r50PVC()
	mapOf(claim, "spec")["volumeName"] = volumeName
	claim["status"] = map[string]any{"phase": "Bound"}
	if !reportMatchesClaim(info, pv, claim) {
		t.Fatal("test binding not accepted")
	}
	for label, change := range map[string]func(map[string]any){
		"claim UID": func(o map[string]any) { mapOf(o, "metadata")["uid"] = "recreated" },
		"identity":  func(o map[string]any) { mapOf(mapOf(o, "metadata"), "labels")[project.OwnerIDLabel] = "another" },
		"storage": func(o map[string]any) {
			mapOf(mapOf(o, "metadata"), "annotations")[project.StorageIDLabel] = "different"
		},
		"volume": func(o map[string]any) { mapOf(o, "spec")["volumeName"] = "another" },
		"generation": func(o map[string]any) {
			mapOf(mapOf(o, "metadata"), "annotations")[project.BootstrapGenerationLabel] = "2"
		},
		"capacity": func(o map[string]any) { mapOf(mapOf(mapOf(o, "spec"), "resources"), "requests")["storage"] = "1Gi" },
		"block":    func(o map[string]any) { mapOf(o, "spec")["volumeMode"] = "Block" },
		"source":   func(o map[string]any) { mapOf(o, "spec")["dataSourceRef"] = map[string]any{"name": "another"} },
		"lost":     func(o map[string]any) { mapOf(o, "status")["phase"] = "Lost" },
	} {
		modified := cloneMap(claim)
		change(modified)
		if reportMatchesClaim(info, pv, modified) {
			t.Errorf("accepted claim with changed %s", label)
		}
	}
}

func TestSchedulingReportChangesAndClears(t *testing.T) {
	h, req := schedulingFixture(t, "ready", 1)
	pv, _ := decodeAdmissionObject(req.OldObject)
	delete(mapOf(pv, "metadata"), "annotations")
	req.OldObject = encodePV(t, pv)
	for _, condition := range []string{"", "insufficient space", "", "temporarily unavailable"} {
		mapOf(pv, "metadata")["annotations"] = map[string]any{schedulingError: condition}
		req.Object = encodePV(t, pv)
		if !h.Review(context.Background(), req).Allowed {
			t.Fatal("rejected a change of condition")
		}
		req.OldObject = req.Object
		if h.Review(context.Background(), req).Allowed {
			t.Fatal("accepted an unchanged report")
		}
	}
}
