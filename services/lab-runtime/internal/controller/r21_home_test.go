package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestLonghornHomeClaimCreatedAndRetained(t *testing.T) {
	s := state(false)
	s.Users[0].Home = policy.HomeProjection{Claim: policy.HomeClaimFor(testUser), Volume: "home-volume",
		Ready: false, BackendKind: "longhorn", StorageClass: "lab-home-longhorn",
		CSIDriver: "driver.longhorn.io", RequestedBytes: func() *int64 { v := int64(1 << 30); return &v }(),
		HardLimitBytes: func() *int64 { v := int64(1 << 30); return &v }()}
	s.Users[0].Quota.HomeStorageBytes = 1 << 30
	api := &fakeKube{applies: map[string]map[string]any{}}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	ctx := context.Background()
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	path := "/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + policy.HomeClaimFor(testUser)
	if api.applied(path) == nil {
		t.Fatal("the Longhorn Home claim was not created before HomeReady")
	}
	// A second scan must be idempotent, not create a second claim.
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	count := 0
	for key := range api.applies {
		if key == path {
			count++
		}
	}
	if count != 1 {
		t.Fatalf("home claim apply count = %d", count)
	}
	// Stopping/removing the workspace does not delete the independent claim.
	s.Users[0].Workspaces = nil
	p.mu.Lock()
	p.state = s
	p.mu.Unlock()
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	if api.applied(path) == nil {
		t.Fatal("the Home claim was deleted with the workspace")
	}
}
