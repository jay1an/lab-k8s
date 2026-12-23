package controller

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func r50ExchangeState(phase, pvcUID, handle string) policy.DesiredState {
	s := state(false)
	uid := int64(31011)
	s.Users[0].Home.UID = &uid
	s.Users[0].Home.GID = &uid
	s.Users[0].Exchange = &policy.ExchangeProjection{
		StorageID: strings.Repeat("1", 32), Claim: "exchange-" + strings.Repeat("1", 32),
		PosixUID: 31011, CapacityBytes: policy.ExchangeCapacityBytes, Generation: 1,
		Phase: phase, PVCUID: pvcUID, VolumeHandle: handle,
	}
	return s
}

func r50ExchangeObjects(claim, pvcUID, handle string) map[string]map[string]any {
	pvcPath := "/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + claim
	return map[string]map[string]any{
		pvcPath: {
			"metadata": map[string]any{"name": claim, "namespace": testNS, "uid": pvcUID,
				"labels":      map[string]any{project.OwnerIDLabel: testUser},
				"annotations": map[string]any{project.ExchangeStorageAnno: "11111111111111111111111111111111"}},
			"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "volumeName": "pvc-00000000-0000-0000-0000-000000000065",
				"accessModes": []any{"ReadWriteMany"}, "resources": map[string]any{"requests": map[string]any{"storage": "10Gi"}}},
			"status": map[string]any{"phase": "Bound", "capacity": map[string]any{"storage": "10Gi"}},
		},
		"/api/v1/persistentvolumes/pvc-00000000-0000-0000-0000-000000000065": {
			"metadata": map[string]any{"name": "pvc-00000000-0000-0000-0000-000000000065"},
			"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "persistentVolumeReclaimPolicy": "Retain",
				"accessModes": []any{"ReadWriteMany"}, "capacity": map[string]any{"storage": "10Gi"},
				"claimRef": map[string]any{"namespace": testNS, "name": claim, "uid": pvcUID},
				"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": handle}},
		},
	}
}

func TestR50ReadyExchangeVerifiedBeforeProjection(t *testing.T) {
	claim := "exchange-" + strings.Repeat("1", 32)
	objects := r50ExchangeObjects(claim, "pvc-uid", "volume-handle")
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	p := &fakePolicy{state: r50ExchangeState("ready", "pvc-uid", "volume-handle")}
	ctrl := newController(t, api, p)
	statuses, err := ctrl.Reconcile(context.Background())
	if err != nil || len(statuses) != 1 {
		t.Fatalf("reconcile: %v %+v", err, statuses)
	}
	ns := api.applied("/api/v1/namespaces/" + testNS)
	if ns == nil {
		t.Fatal("namespace not applied")
	}
	ann := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	if ann[project.ExchangeClaimAnno] != claim || ann[project.ExchangePhaseAnno] != "ready" {
		t.Fatalf("annotations=%v", ann)
	}
	if api.applied("/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/"+claim) != nil {
		t.Fatal("W3 projected an exchange PVC")
	}

}

func TestReadyExchangeRejectsForeignOwner(t *testing.T) {
	claim := "exchange-" + strings.Repeat("1", 32)
	objects := r50ExchangeObjects(claim, "pvc-uid", "volume-handle")
	pvc := objects["/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/"+claim]
	nestedMap(nestedMap(pvc, "metadata"), "labels")[project.OwnerIDLabel] = "other"
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	ctrl := newController(t, api, &fakePolicy{state: r50ExchangeState("ready", "pvc-uid", "volume-handle")})
	if _, err := ctrl.Reconcile(context.Background()); err == nil {
		t.Fatal("foreign owner accepted")
	}
}

func TestR50ReadyExchangeRejectsWrongBinding(t *testing.T) {
	claim := "exchange-" + strings.Repeat("1", 32)
	objects := r50ExchangeObjects(claim, "pvc-uid", "different-handle")
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	ctrl := newController(t, api, &fakePolicy{state: r50ExchangeState("ready", "pvc-uid", "volume-handle")})
	if _, err := ctrl.Reconcile(context.Background()); err == nil {
		t.Fatal("wrong CSI handle accepted")
	}
	if api.applied("/api/v1/namespaces/"+testNS) != nil {
		t.Fatal("namespace applied despite failed verification")
	}
}

func TestR50PendingReservesWithoutPvcAndRevokedBlocksOldMount(t *testing.T) {
	claim := "exchange-" + strings.Repeat("1", 32)
	api := &fakeKube{applies: map[string]map[string]any{}}
	ctrl := newController(t, api, &fakePolicy{state: r50ExchangeState("pending", "", "")})
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	quota := api.applied("/api/v1/namespaces/" + testNS + "/resourcequotas/lab-runtime-budget")
	hard := quota["spec"].(map[string]any)["hard"].(map[string]any)
	if hard["persistentvolumeclaims"] != "1" || hard["requests.storage"] != "10737418240" || hard["pods"] != "1" {
		t.Fatalf("pending quota not reserved: %v", hard)
	}
	if api.applied("/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/"+claim) != nil {
		t.Fatal("pending created the exchange PVC")
	}

	podsPath := "/api/v1/namespaces/" + testNS + "/pods"
	pod := map[string]any{"metadata": map[string]any{"name": "old-workspace"},
		"spec": map[string]any{"volumes": []any{map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": claim}}}}}
	api2 := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{podsPath: {"items": []any{pod}}}}
	ctrl2 := newController(t, api2, &fakePolicy{state: r50ExchangeState("revoked", "pvc-uid", "handle")})
	statuses, err := ctrl2.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(statuses) != 1 || statuses[0].Ready {
		t.Fatalf("old exchange mount was not marked blocked: %+v", statuses)
	}
	ns := api2.applied("/api/v1/namespaces/" + testNS)
	ann := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	if ann[project.ExchangeMountStateAnno] != "old-mount-present" {
		t.Fatalf("mount state=%v", ann)
	}
}
