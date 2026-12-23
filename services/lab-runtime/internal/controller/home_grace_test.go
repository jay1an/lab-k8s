package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"reflect"
	"sync/atomic"
	"testing"

	"lab.example.org/lab-runtime/internal/homegrace"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

type graceObj = map[string]any

func graceFixture(t *testing.T) (policy.User, graceObj, graceObj) {
	t.Helper()
	raw, err := os.ReadFile("../homegrace/testdata/defaulted.json")
	if err != nil {
		t.Fatal(err)
	}
	var pod graceObj
	if err := json.Unmarshal(raw, &pod); err != nil {
		t.Fatal(err)
	}
	b, ok := homegrace.Match(pod, testUser, false)
	if !ok {
		t.Fatal("fixture")
	}
	m := nestedMap(pod, "metadata")
	m["uid"] = "44444444-4444-4444-8444-444444444444"
	nestedMap(pod, "spec")["nodeName"] = b.Node
	u := state(true).Users[0]
	u.Home = policy.HomeProjection{Ready: true, Initialized: true, BackendKind: "longhorn", CSIDriver: "driver.longhorn.io", StorageClass: "lab-home-longhorn",
		Claim: policy.HomeClaimFor(testUser), Volume: "pvc-" + b.PVCUID}
	w := u.Workspaces[0]
	parent := graceObj{"metadata": graceObj{"name": b.Parent, "namespace": testNS, "uid": testUID, "labels": graceObj{
		"app": "coder-workspace", project.WorkspaceIDLabel: testWS, project.ManagedByLabel: project.ManagedByValue,
		project.OwnerIDLabel: testUser, "lab.example/coder-owner": testUser, "lab.example/build-id": w.BuildID,
		"lab.example/reservation-id": w.ReservationID, "lab.example/spec-revision": "1"}},
		"spec": graceObj{"nodeName": b.Node, "nodeSelector": graceObj{"lab.example/role": "compute"},
			"volumes":    []any{graceObj{"name": "home", "persistentVolumeClaim": graceObj{"claimName": u.Home.Claim}}},
			"containers": []any{graceObj{"name": "dev"}}},
		"status": graceObj{"phase": "Running", "conditions": []any{graceObj{"type": "Ready", "status": "True"}}}}
	return u, parent, pod
}

func TestGraceDoesNotHoldOrPrematurelyReleaseReservation(t *testing.T) {
	for _, tc := range []string{"normal", "terminating", "drift", "wrong-volume"} {
		t.Run(tc, func(t *testing.T) {
			u, parent, pod := graceFixture(t)
			switch tc {
			case "terminating":
				nestedMap(pod, "metadata")["deletionTimestamp"] = "now"
			case "drift":
				nestedMap(pod, "spec")["hostNetwork"] = true
			case "wrong-volume":
				nestedMap(nestedMap(pod, "metadata"), "labels")["lab.example/pvc-uid"] = testUID
			}
			api := &fakeKube{applies: map[string]graceObj{}, pods: []graceObj{parent, pod}}
			ps := &fakePolicy{state: state(true)}
			ps.state.Users[0] = u
			ctrl := newController(t, api, ps)
			ctrl.HomeGraceOwners = []string{testUser}
			observed := State{Observed: map[string]Observed{}}
			for i := 0; i < 3; i++ {
				if i == 1 {
					api.mu.Lock()
					api.pods = []graceObj{pod}
					api.mu.Unlock()
				}
				if err := ctrl.observe(context.Background(), ps.state, &observed); err != nil {
					t.Fatal(err)
				}
				want := 0
				if i == 2 && (tc == "normal" || tc == "terminating") {
					want = 1
				}
				ps.mu.Lock()
				got := len(ps.releases)
				ps.mu.Unlock()
				if got != want {
					t.Fatalf("scan %d released %d times, want %d", i, got, want)
				}
			}
		})
	}
}

func TestGraceLifecycle(t *testing.T) {
	u, parent, pod := graceFixture(t)
	b, ok := homegrace.Candidate(u, parent)
	if !ok {
		t.Fatal("candidate")
	}
	var creates, deletes atomic.Int32
	root := "/api/v1/namespaces/" + testNS
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Method + " " + r.URL.Path {
		case "GET " + root:
			json.NewEncoder(w).Encode(graceObj{"metadata": graceObj{"annotations": graceObj{project.RevisionAnno: "3"}}})
		case "GET " + root + "/persistentvolumeclaims/" + u.Home.Claim:
			json.NewEncoder(w).Encode(graceObj{"metadata": graceObj{"name": u.Home.Claim, "namespace": testNS, "uid": b.PVCUID,
				"labels": graceObj{project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: testUser, "lab.example/home-backend": "longhorn"}},
				"spec":   graceObj{"storageClassName": u.Home.StorageClass, "volumeName": u.Home.Volume, "accessModes": []any{"ReadWriteMany"}},
				"status": graceObj{"phase": "Bound"}})
		case "GET " + root + "/pods/" + b.Parent:
			json.NewEncoder(w).Encode(parent)
		case "POST " + root + "/pods":
			var body graceObj
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil || !reflect.DeepEqual(body, b.Pod()) {
				t.Error("body")
			}
			creates.Add(1)
			w.WriteHeader(201)
			json.NewEncoder(w).Encode(pod)
		case "DELETE " + root + "/pods/" + homegrace.Name:
			var body graceObj
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil || nestedMap(body, "preconditions")["uid"] != nestedMap(pod, "metadata")["uid"] ||
				body["propagationPolicy"] != "Background" || body["gracePeriodSeconds"] != nil {
				t.Error("deletion lost grace or identity")
			}
			deletes.Add(1)
			w.WriteHeader(200)
		default:
			t.Error("unexpected call", r.Method, r.URL.Path)
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	c := Controller{Client: client}
	run := func(user policy.User, ps []graceObj, n, d int32) {
		t.Helper()
		if err := c.ensureHomeGrace(context.Background(), user, ps, nil); err != nil {
			t.Fatal(err)
		}
		if creates.Load() != n || deletes.Load() != d {
			t.Fatalf("created %d deleted %d, expected %d %d", creates.Load(), deletes.Load(), n, d)
		}
	}
	run(u, []graceObj{parent}, 0, 0)
	c.HomeGraceOwners = []string{testUser}
	old := u
	old.Revision = 1
	run(old, []graceObj{parent}, 0, 0)
	run(u, []graceObj{parent}, 1, 0)
	run(u, []graceObj{parent, pod}, 1, 0)
	run(u, []graceObj{pod}, 1, 0)
	_, _, taskGrace := graceFixture(t)
	ref := nestedMap(taskGrace, "metadata")["ownerReferences"].([]any)[0].(graceObj)
	ref["name"] = "lab-train-" + testUID + "-abcde"
	jobPod := graceObj{"metadata": graceObj{"uid": ref["uid"], "name": ref["name"]}, "status": graceObj{"phase": "Running"}}
	c.TrainingOwners = []string{testUser}
	run(u, []graceObj{taskGrace, jobPod}, 1, 0)
	nestedMap(jobPod, "status")["phase"] = "Succeeded"
	run(u, []graceObj{jobPod, taskGrace}, 1, 1)
	run(u, []graceObj{taskGrace}, 1, 2)
	nestedMap(jobPod, "status")["phase"] = "Running"
	c.TrainingOwners = nil
	run(u, []graceObj{taskGrace, jobPod}, 1, 3)
	deletes.Store(0)
	u.Status = "suspended"
	run(u, []graceObj{pod}, 1, 1)
	u.Status = "active"
	pod["status"] = graceObj{"phase": "Failed", "reason": "DeadlineExceeded"}
	run(u, []graceObj{pod}, 1, 2)
	delete(pod, "status")
	c.HomeGraceOwners = nil
	run(u, []graceObj{pod}, 1, 3)
	nestedMap(pod, "spec")["hostPID"] = true
	run(u, []graceObj{pod}, 1, 3)
}
