package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func homeTaskState() policy.DesiredState {
	s := state(false)
	uid, gid := int64(10001), int64(10001)
	limit := int64(1 << 30)
	s.Users[0].Home = policy.HomeProjection{Claim: policy.HomeClaimFor(testUser), Ready: true,
		BackendKind: "longhorn", StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io",
		UID: &uid, GID: &gid, HardLimitBytes: &limit, Enforce: "longhorn", Initialized: true}
	s.Users[0].Quota.HomeStorageBytes = limit
	return s
}

func homeTaskObjects(owner string, capacity int64, phase string) map[string]map[string]any {
	labels := map[string]any{"lab.example/owner-id": owner, "lab.example/managed-by": "lab-runtime"}
	pvc := map[string]any{"metadata": map[string]any{"uid": "pvc-uid", "labels": labels},
		"spec": map[string]any{"storageClassName": "lab-home-longhorn", "volumeName": "pv-home",
			"accessModes": []any{"ReadWriteMany"},
			"resources":   map[string]any{"requests": map[string]any{"storage": "1Gi"}}},
		"status": map[string]any{"phase": phase, "capacity": map[string]any{"storage": quantityString(capacity)}}}
	pv := map[string]any{"spec": map[string]any{
		"capacity": map[string]any{"storage": quantityString(capacity)},
		"claimRef": map[string]any{"uid": "pvc-uid", "name": policy.HomeClaimFor(testUser)},
		"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": "vol-home"}}}
	return map[string]map[string]any{
		"pv/pv-home": pv,
		"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser): pvc,
	}
}

func quantityString(bytes int64) string {
	if bytes == 1<<30 {
		return "1Gi"
	}
	return "512Mi"
}

func TestHomeTaskReportsObservedBoundVolume(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	p := &fakePolicy{state: s}
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
		QuotaBytes: 1 << 30, Operation: "provision", Attempt: 1, LeaseID: "lease-1", WorkerID: "w3"}
	p.homeTask = task
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	// Point both clients at the same fake server.
	ctrl.Policy = ctrl.StoragePolicy
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeReports) != 1 || p.homeReports[0].Status != "READY" || p.homeReports[0].Longhorn == nil ||
		p.homeReports[0].Longhorn.PVCUID != "pvc-uid" || p.homeReports[0].Longhorn.CapacityBytes != 1<<30 {
		t.Fatalf("home report = %+v", p.homeReports)
	}
}

func TestHomeTaskWaitsWhenNotBound(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Pending")}
	p := &fakePolicy{state: s, homeTask: &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser,
		Namespace: testNS, QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-1"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeReports) != 0 {
		t.Fatalf("a Pending volume must not report READY: %+v", p.homeReports)
	}
}

func TestHomeTaskRejectsWrongOwner(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects("99999999-9999-4999-8999-999999999999", 1<<30, "Bound")}
	p := &fakePolicy{state: s, homeTask: &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser,
		Namespace: testNS, QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-1"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeReports) != 1 || p.homeReports[0].Status != "FAILED" {
		t.Fatalf("wrong owner must be reported as FAILED: %+v", p.homeReports)
	}
}

func TestHomeTaskWaitsForResizeCapacity(t *testing.T) {
	s := homeTaskState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	p := &fakePolicy{state: s, homeTask: &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser,
		Namespace: testNS, QuotaBytes: 2 << 30, Operation: "resize", Attempt: 1, LeaseID: "lease-1"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeReports) != 0 {
		t.Fatalf("an unobserved resize target must stay pending: %+v", p.homeReports)
	}
}
