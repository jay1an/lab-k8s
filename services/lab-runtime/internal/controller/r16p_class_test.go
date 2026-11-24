package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func classedSSDObjects(t *testing.T, state *desired.State, user policy.User, class string) (map[string]any, map[string]any) {
	t.Helper()
	state.SSDStorageClass = class
	var pv, pvc map[string]any
	for _, object := range project.UserObjects(state, desiredUser(user)) {
		switch object.Resource.Plural {
		case "persistentvolumes":
			pv = nCopy(object.Body)
		case "persistentvolumeclaims":
			pvc = nCopy(object.Body)
		}
	}
	if pv == nil || pvc == nil {
		t.Fatal("missing SSD objects")
	}
	if got := stringValue(nestedMap(pv, "spec")["storageClassName"]); got != class {
		t.Fatalf("rendered pv class=%q want %q", got, class)
	}
	if got := stringValue(nestedMap(pvc, "spec")["storageClassName"]); got != class {
		t.Fatalf("rendered pvc class=%q want %q", got, class)
	}
	nestedMap(pv, "metadata")["uid"] = "11111111-1111-4111-8111-111111111111"
	nestedMap(pv, "spec")["claimRef"] = map[string]any{"name": "ssd-claim", "namespace": testNS, "uid": "22222222-2222-4222-8222-222222222222"}
	nestedMap(pvc, "metadata")["uid"] = "22222222-2222-4222-8222-222222222222"
	pvc["status"] = map[string]any{"phase": "Bound", "capacity": map[string]any{"storage": "33554432"}}
	return pv, pvc
}

func TestClassedBoundVolumeEntersExpansion(t *testing.T) {
	s := nState()
	pv, pvc := classedSSDObjects(t, &desired.State{}, s.Users[0], "lab-ssd")
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{
		"pv/ssd-pv": pv,
		"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/ssd-claim": pvc}}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	ctrl.SSDStorageClass = "lab-ssd"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatalf("baseline: %v", err)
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
		t.Fatalf("classed expansion: %v", err)
	}
	applied := api.applies["/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/ssd-claim"]
	request := quantityBytes(stringValue(nestedMap(nestedMap(nestedMap(applied, "spec"), "resources"), "requests")["storage"]))
	if request != grown {
		t.Fatalf("request=%d want=%d", request, grown)
	}
	if len(p.bindingCalls) == 0 || p.bindingCalls[len(p.bindingCalls)-1].Ready {
		t.Fatal("the old observed capacity cannot confirm the larger target")
	}
}

func TestOldEmptyClassVolumeGrowthIsRefusedWithoutWrites(t *testing.T) {
	s := nState()
	pv, pvc := classedSSDObjects(t, &desired.State{}, s.Users[0], "")
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{
		"pv/ssd-pv": pv,
		"/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/ssd-claim": pvc}}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	ctrl.SSDStorageClass = "lab-ssd"
	if _, err := ctrl.Reconcile(context.Background()); err == nil {
		t.Fatal("an old empty-class volume must not be silently migrated or expanded")
	}
	if api.applies["/api/v1/namespaces/"+testNS+"/persistentvolumeclaims/ssd-claim"] != nil {
		t.Fatal("the old claim was written before the class migration decision")
	}
}
