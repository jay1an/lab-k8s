package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestHomeTaskRunsControlledInitBeforeReady(t *testing.T) {
	s := homeTaskState()
	s.Users[0].Home.Initialized = false
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	api.getObjects["/api/v1/namespaces/"+testNS+"/pods/home-init-11111111111141118111111111111111"] =
		map[string]any{"status": map[string]any{"phase": "Succeeded"}}
	p := &fakePolicy{state: s, homeTask: &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser,
		Namespace: testNS, QuotaBytes: 1 << 30, Attempt: 2, LeaseID: "lease-2"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.HomeInitImage = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeInitBodies) != 1 || p.homeInitBodies[0]["pvc_uid"] != "pvc-uid" ||
		p.homeInitBodies[0]["attempt"] != float64(2) {
		t.Fatalf("init request = %+v", p.homeInitBodies)
	}
	if len(p.homeReports) != 1 || p.homeReports[0].Status != "READY" {
		t.Fatalf("final READY after init = %+v", p.homeReports)
	}
}

func TestHomeTaskWaitsForInitPod(t *testing.T) {
	s := homeTaskState()
	s.Users[0].Home.Initialized = false
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: homeTaskObjects(testUser, 1<<30, "Bound")}
	api.getObjects["/api/v1/namespaces/"+testNS+"/pods/home-init-11111111111141118111111111111111"] =
		map[string]any{"status": map[string]any{"phase": "Running"}}
	p := &fakePolicy{state: s, homeTask: &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser,
		Namespace: testNS, QuotaBytes: 1 << 30, Attempt: 1, LeaseID: "lease-1"}}
	ctrl := newController(t, api, p)
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "w3"
	ctrl.HomeInitImage = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(p.homeInitBodies) != 0 || len(p.homeReports) != 0 {
		t.Fatalf("running init must stay pending: %+v %+v", p.homeInitBodies, p.homeReports)
	}
}
