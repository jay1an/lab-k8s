package controller

import (
	"context"
	"encoding/json"
	"reflect"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func studentState() policy.DesiredState {
	s := state(false)
	uid, home := int64(200001), int64(20)<<30
	u := &s.Users[0]
	u.Workspaces = nil
	u.ManagedStudent = true
	u.Quota = policy.QuotaProjection{CPUMillicores: 2000, MemoryBytes: 8 << 30, Pods: 1, HomeStorageBytes: home, EphemeralStorageByte: 128 << 20}
	u.Home = policy.HomeProjection{
		Namespace: testNS, Claim: policy.HomeClaimFor(testUser), UID: &uid, GID: &uid,
		StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", BackendKind: "longhorn", RequestedBytes: &home,
	}
	return s
}

func TestStudentEnrollmentRequiresBothScopes(t *testing.T) {
	for _, enabled := range []bool{false, true} {
		for _, registered := range []bool{false, true} {
			s := studentState()
			s.Users[0].ManagedStudent = registered
			api := &fakeKube{applies: map[string]map[string]any{}}
			ctrl := newController(t, api, &fakePolicy{state: s})
			ctrl.PilotOwners = []string{"22222222-2222-4222-8222-222222222222"}
			ctrl.ManagedStudents = enabled
			status, err := ctrl.Reconcile(context.Background())
			if err != nil {
				t.Fatal(err)
			}
			if !enabled || !registered {
				if len(status) > 0 || len(api.applies) > 0 {
					t.Fatal("unapproved scope")
				}
				continue
			}
			if len(status) != 1 || !status[0].Ready {
				t.Fatalf("namespace %+v", status)
			}
			base := "/api/v1/namespaces/" + testNS
			hard := nestedMap(nestedMap(api.applied(base+"/resourcequotas/lab-runtime-budget"), "spec"), "hard")
			if hard["pods"] != "2" || hard["persistentvolumeclaims"] != "1" || hard["requests.storage"] != "21474836480" ||
				hard["requests.nvidia.com/gpu"] != "0" || hard["limits.nvidia.com/gpu"] != "0" {
				t.Fatalf("namespace ceiling %+v", hard)
			}
			disk := api.applied(base + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser))
			if nestedMap(disk, "spec")["storageClassName"] != "lab-home-longhorn" {
				t.Fatalf("home %+v", disk)
			}
			labels := nestedMap(nestedMap(disk, "metadata"), "labels")
			if labels["recurring-job.longhorn.io/source"] != "enabled" ||
				labels["recurring-job-group.longhorn.io/coder-home"] != "enabled" {
				t.Fatalf("student Home is not in the shared daily group: %+v", labels)
			}
			net := api.applied("/apis/networking.k8s.io/v1/namespaces/" + testNS + "/networkpolicies/lab-runtime-python-index")
			var want map[string]any
			if err := json.Unmarshal([]byte(`{
				"policyTypes":["Egress"],
				"podSelector":{"matchLabels":{"app":"coder-workspace","lab.example/managed-by":"lab-runtime","lab.example/owner-id":"`+testUser+`"},
				    "matchExpressions":[{"key":"lab.example/workspace-id","operator":"Exists"}]},
				"egress":[{"ports":[{"protocol":"TCP","port":8443}],"to":[{"namespaceSelector":{"matchLabels":{"kubernetes.io/metadata.name":"lab-python-index"}},
				    "podSelector":{"matchLabels":{"app":"lab-python-index"}}}]}]
			}`), &want); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(want, net["spec"]) {
				t.Fatalf("unexpected package access %+v", net)
			}
		}
	}
}

func TestStudentEnrollmentSuspendedNoPackageAccess(t *testing.T) {
	s := studentState()
	s.Users[0].Status = "suspended"
	api := &fakeKube{applies: map[string]map[string]any{}}
	ctrl := newController(t, api, &fakePolicy{state: s})
	ctrl.PilotOwners = []string{"22222222-2222-4222-8222-222222222222"}
	ctrl.ManagedStudents = true
	status, err := ctrl.Reconcile(context.Background())
	if err != nil || len(status) != 1 || !status[0].Suspended {
		t.Fatalf("suspend: %+v %v", status, err)
	}
	net := api.applied("/apis/networking.k8s.io/v1/namespaces/" + testNS + "/networkpolicies/lab-runtime-python-index")
	if len(nestedMap(net, "spec")["egress"].([]any)) != 0 {
		t.Fatal("package access for suspended owner")
	}
}

func TestStudentEnrollmentRejectsInconsistentHome(t *testing.T) {
	for _, change := range []func(*policy.HomeProjection){
		func(h *policy.HomeProjection) { h.Namespace = "other" },
		func(h *policy.HomeProjection) { h.Claim = "other" },
		func(h *policy.HomeProjection) { h.Ready = true },
		func(h *policy.HomeProjection) { h.UID = nil },
		func(h *policy.HomeProjection) { bad := int64(12345); h.GID = &bad },
		func(h *policy.HomeProjection) { h.StorageClass = "other" },
		func(h *policy.HomeProjection) { h.RequestedBytes = nil },
	} {
		s := studentState()
		change(&s.Users[0].Home)
		if err := s.Validate(); err == nil {
			t.Fatal("accepted inconsistent home")
		}
	}
}
