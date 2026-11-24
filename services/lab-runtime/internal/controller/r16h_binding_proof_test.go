package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func hBindingObjects() (map[string]any, map[string]any) {
	labels := map[string]any{"lab.example/owner-id": testUser, "app.kubernetes.io/managed-by": "lab-runtime", "lab.example/ssd-space-id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
	pv := map[string]any{"metadata": map[string]any{"name": "ssd-pv", "uid": "pv-instance", "labels": labels}, "spec": map[string]any{"capacity": map[string]any{"storage": "10737418240"}, "accessModes": []any{"ReadWriteMany"}, "persistentVolumeReclaimPolicy": "Retain", "claimRef": map[string]any{"namespace": testNS, "name": "ssd-claim", "uid": "claim-current"}, "storageClassName": "", "volumeMode": "Filesystem", "csi": map[string]any{"driver": "nfs.csi.k8s.io", "volumeHandle": "10.0.0.213#/data/lab-ssd/users/own", "volumeAttributes": map[string]any{"server": "10.0.0.213", "share": "/data/lab-ssd/users/own"}}}}
	pvc := map[string]any{"metadata": map[string]any{"name": "ssd-claim", "namespace": testNS, "uid": "claim-current", "labels": labels}, "spec": map[string]any{"volumeName": "ssd-pv", "resources": map[string]any{"requests": map[string]any{"storage": "10737418240"}}}, "status": map[string]any{"phase": "Bound", "capacity": map[string]any{"storage": "10737418240"}}}
	return pv, pvc
}

func hUser() policy.User {
	uid, gid, capacity := int64(10001), int64(10001), int64(10<<30)
	user := state(false).Users[0]
	user.SSD = &policy.SSDProjection{SpaceID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", OwnerID: testUser, Namespace: testNS, Status: "PROVISIONING", BackendReady: true, Claim: "ssd-claim", PV: "ssd-pv", NFSServer: "10.0.0.213", NFSPath: "/data/lab-ssd/users/own", UID: &uid, GID: &gid, Capacity: &capacity, Revision: 1}
	return user
}

func TestCoordinatorR16HBindingRequiresActualCapacityAndInstance(t *testing.T) {
	for _, name := range []string{"valid", "wrong-capacity", "foreign-share", "stale-claim-instance"} {
		t.Run(name, func(t *testing.T) {
			pv, pvc := hBindingObjects()
			user := hUser()
			switch name {
			case "wrong-capacity":
				pvc["status"].(map[string]any)["capacity"].(map[string]any)["storage"] = "1"
			case "foreign-share":
				pv["spec"].(map[string]any)["csi"].(map[string]any)["volumeAttributes"].(map[string]any)["share"] = "/data/lab-ssd/users/foreign"
			case "stale-claim-instance":
				pv["spec"].(map[string]any)["claimRef"].(map[string]any)["uid"] = "old-claim-instance"
			}
			kubeAPI := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{"pv/ssd-pv": pv, "/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/ssd-claim": pvc}}
			policyAPI := &fakePolicy{state: state(false)}
			ctrl := newController(t, kubeAPI, policyAPI)
			err := ctrl.reportSSDBinding(context.Background(), user, desiredSSD(user.SSD))
			if name == "valid" {
				if err != nil || len(policyAPI.bindingCalls) != 1 || !policyAPI.bindingCalls[0].Ready {
					t.Fatalf("valid binding rejected: %v %+v", err, policyAPI.bindingCalls)
				}
				return
			}
			for _, call := range policyAPI.bindingCalls {
				if call.Ready {
					t.Fatalf("invalid actual binding was reported Ready (%s): %+v", name, call)
				}
			}
		})
	}
}

func TestCoordinatorR16HForeignPVIsRejectedBeforeApply(t *testing.T) {
	pv, pvc := hBindingObjects()
	user := hUser()
	// Keep the immutable source identical; only the existing ownership is foreign.
	meta := pv["metadata"].(map[string]any)
	meta["labels"] = map[string]any{"lab.example/owner-id": "99999999-9999-4999-8999-999999999999"}
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{"pv/ssd-pv": pv, "/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/ssd-claim": pvc}}
	snapshot := state(false)
	snapshot.Users[0] = user
	policyAPI := &fakePolicy{state: snapshot}
	ctrl := newController(t, kubeAPI, policyAPI)
	_, err := ctrl.Reconcile(context.Background())
	if kubeAPI.applied("/api/v1/persistentvolumes/ssd-pv") != nil {
		t.Error("controller force-applied the desired object over a PV with a foreign owner")
	}
	if err == nil {
		t.Error("foreign existing PV was not refused before mutation")
	}
}
