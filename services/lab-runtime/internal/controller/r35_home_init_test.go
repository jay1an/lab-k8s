package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func completedHomeInitPod(image string) map[string]any {
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Username: "alice",
		Namespace: testNS, Attempt: 1, LeaseID: "lease", WorkerID: "worker"}
	_, pod := HomeInitPodObject(image, task, policy.HomeClaimFor(testUser), "pvc-uid", testNS, 10001, 10001)
	pod["metadata"].(map[string]any)["uid"] = "init-pod-uid"
	pod["status"] = map[string]any{"phase": "Succeeded", "containerStatuses": []any{
		map[string]any{"state": map[string]any{"terminated": map[string]any{"exitCode": float64(0)}}},
	}}
	return pod
}

func TestCompletedVerifiedHomeInitDoesNotBlockNeverCreatedRelease(t *testing.T) {
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{completedHomeInitPod(image)},
		getObjects: map[string]map[string]any{"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser): {
			"metadata": map[string]any{"name": policy.HomeClaimFor(testUser), "uid": "pvc-uid"}}}}
	policyAPI := &fakePolicy{state: state(true), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.HomeInitImage = image
	ctrl.ReleaseAfterMisses = 2
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("completed init blocked never-created release: %+v", policyAPI.neverCreatedCalls)
	}
}

func TestUnknownObjectStillBlocksNeverCreatedRelease(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{{
		"metadata": map[string]any{"name": "unknown", "namespace": testNS, "uid": "unknown-uid"},
		"spec":     map[string]any{"containers": []any{map[string]any{"name": "x"}}},
		"status":   map[string]any{"phase": "Running"},
	}}}
	policyAPI := &fakePolicy{state: state(true), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.HomeInitImage = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	ctrl.ReleaseAfterMisses = 2
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("unknown object released capacity: %+v", policyAPI.neverCreatedCalls)
	}
}

func TestUnverifiedHomeInitPodsStillBlockNeverCreated(t *testing.T) {
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	validPVC := map[string]any{"metadata": map[string]any{"name": policy.HomeClaimFor(testUser), "uid": "pvc-uid"}}
	cases := map[string]struct {
		pod  map[string]any
		pvcs map[string]map[string]any
	}{
		"wrong-pvc-uid":       {pod: completedHomeInitPod(image), pvcs: map[string]map[string]any{"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser): validPVC}},
		"missing-home-volume": {pod: completedHomeInitPod(image), pvcs: map[string]map[string]any{"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser): validPVC}},
		"still-running":       {pod: completedHomeInitPod(image), pvcs: map[string]map[string]any{"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser): validPVC}},
		"read-failure":        {pod: completedHomeInitPod(image)},
	}
	cases["wrong-pvc-uid"].pod["metadata"].(map[string]any)["labels"].(map[string]any)["lab.example/pvc-uid"] = "different-pvc"
	delete(cases["missing-home-volume"].pod["spec"].(map[string]any), "volumes")
	cases["still-running"].pod["status"].(map[string]any)["phase"] = "Running"
	for name, tc := range cases {
		t.Run(name, func(t *testing.T) {
			api := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{tc.pod}, getObjects: tc.pvcs}
			policyAPI := &fakePolicy{state: state(true), neverCreatedRelease: true}
			ctrl := newController(t, api, policyAPI)
			ctrl.HomeInitImage = image
			ctrl.ReleaseAfterMisses = 2
			for i := 0; i < 2; i++ {
				if _, err := ctrl.Reconcile(context.Background()); err != nil {
					t.Fatal(err)
				}
			}
			policyAPI.mu.Lock()
			defer policyAPI.mu.Unlock()
			if len(policyAPI.neverCreatedCalls) != 0 {
				t.Fatalf("%s released capacity: %+v", name, policyAPI.neverCreatedCalls)
			}
		})
	}
}

func TestHomeInitHomeMountMustUseVerifiedPVCVolume(t *testing.T) {
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	pod := completedHomeInitPod(image)
	spec := pod["spec"].(map[string]any)
	spec["volumes"] = append(spec["volumes"].([]any), map[string]any{"name": "empty", "emptyDir": map[string]any{}})
	spec["containers"].([]any)[0].(map[string]any)["volumeMounts"] = []any{map[string]any{"name": "empty", "mountPath": "/home"}}
	claim := policy.HomeClaimFor(testUser)
	api := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{pod},
		getObjects: map[string]map[string]any{"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + claim: {
			"metadata": map[string]any{"name": claim, "uid": "pvc-uid"}}}}
	policyAPI := &fakePolicy{state: state(true), neverCreatedRelease: true}
	ctrl := newController(t, api, policyAPI)
	ctrl.HomeInitImage = image
	ctrl.ReleaseAfterMisses = 2
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("home PVC exists but /home uses emptyDir: %d releases, want 0", len(policyAPI.neverCreatedCalls))
	}
}
