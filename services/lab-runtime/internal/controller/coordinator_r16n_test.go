package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func nState() policy.DesiredState {
	s := state(false)
	uid, gid, capacity := int64(10001), int64(10001), int64(32<<20)
	s.Users[0].Workspaces = nil
	s.Users[0].SSD = &policy.SSDProjection{SpaceID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", OwnerID: testUser,
		Namespace: testNS, Status: "PROVISIONING", BackendReady: true, Claim: "ssd-claim", PV: "ssd-pv",
		NFSServer: "10.0.0.213", NFSPath: "/data/lab-ssd/users/11111111111141118111111111111111",
		UID: &uid, GID: &gid, Capacity: &capacity, Revision: 1}
	return s
}

func nCopy(in map[string]any) map[string]any {
	raw, err := json.Marshal(in)
	if err != nil {
		panic(err)
	}
	out := map[string]any{}
	if err := json.Unmarshal(raw, &out); err != nil {
		panic(err)
	}
	return out
}

func TestCoordinatorR16NInitialPVCFailureCanResume(t *testing.T) {
	s := nState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{}}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	base := api.server(t)
	t.Cleanup(base.Close)
	failed := false
	proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !failed && r.Method == http.MethodPatch && strings.Contains(r.URL.Path, "/persistentvolumeclaims/") {
			failed = true
			http.Error(w, "synthetic transient PVC apply failure", 503)
			return
		}
		base.Config.Handler.ServeHTTP(w, r)
	}))
	t.Cleanup(proxy.Close)
	client, err := kube.New(proxy.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	ctrl.Client = client
	if _, err := ctrl.Reconcile(context.Background()); err == nil || !failed {
		t.Fatalf("did not exercise partial creation: %v failed=%v", err, failed)
	}
	pv := api.applies["/api/v1/persistentvolumes/ssd-pv"]
	if pv == nil {
		t.Fatal("PV was not actually written before the PVC failure")
	}
	pv = nCopy(pv)
	nestedMap(pv, "metadata")["uid"] = "11111111-1111-4111-8111-111111111111"
	// A real first-create PV has no old PVC instance claimRef. Do not confuse
	// this safe retry with a retained PV claimed by a missing/deleted PVC.
	if stringValue(nestedMap(nestedMap(pv, "spec"), "claimRef")["uid"]) != "" {
		t.Fatal("fixture unexpectedly contains an old PVC instance")
	}
	api.getObjects["pv/ssd-pv"] = pv
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("valid initial PV-only retry remained blocked: %v", err)
	}
	path := "/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/ssd-claim"
	if api.applies[path] == nil {
		t.Fatal("missing PVC was not created on retry")
	}
	if nestedMap(api.getObjects["pv/ssd-pv"], "metadata")["uid"] != "11111111-1111-4111-8111-111111111111" {
		t.Fatal("retry replaced the retained PV")
	}
}

func TestCoordinatorR16NBoundVolumeCanEnterExpansion(t *testing.T) {
	s := nState()
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{}}
	for _, obj := range project.UserObjects(&desired.State{}, desiredUser(s.Users[0])) {
		if obj.Resource.Plural == "persistentvolumes" {
			pv := nCopy(obj.Body)
			nestedMap(pv, "metadata")["uid"] = "11111111-1111-4111-8111-111111111111"
			nestedMap(pv, "spec")["claimRef"] = map[string]any{"name": "ssd-claim", "namespace": testNS, "uid": "22222222-2222-4222-8222-222222222222"}
			api.getObjects["pv/ssd-pv"] = pv
		} else if obj.Resource.Plural == "persistentvolumeclaims" {
			pvc := nCopy(obj.Body)
			nestedMap(pvc, "metadata")["uid"] = "22222222-2222-4222-8222-222222222222"
			pvc["status"] = map[string]any{"phase": "Bound", "capacity": map[string]any{"storage": "33554432"}}
			api.getObjects["/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/ssd-claim"] = pvc
		}
	}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("valid bound baseline failed: %v", err)
	}
	grown := int64(48 << 20)
	s.Users[0].SSD.Capacity = &grown
	s.Users[0].SSD.Revision++
	s.Users[0].Revision++
	s.Revision++
	p.mu.Lock()
	p.state = s
	p.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("matching bound volume could not enter 32->48MiB expansion: %v", err)
	}
	pvc := api.applies["/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/ssd-claim"]
	request := quantityBytes(stringValue(nestedMap(nestedMap(nestedMap(pvc, "spec"), "resources"), "requests")["storage"]))
	if request != grown {
		t.Fatalf("expansion request=%d want=%d", request, grown)
	}
	if len(p.bindingCalls) == 0 || p.bindingCalls[len(p.bindingCalls)-1].Ready {
		t.Fatal("old observed capacity cannot confirm the larger target ready")
	}
}
