package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestCoordinatorHomeWithProductionDefaultClock(t *testing.T) {
	policyAPI := &fakePolicy{}
	ctrl := newController(t, &fakeKube{applies: map[string]map[string]any{}}, policyAPI)
	ctrl.Now = nil // The production constructor does not inject a test clock.
	ctrl.StoragePolicy = ctrl.Policy
	ctrl.WorkerID = "production-default-clock-review"
	defer func() {
		if r := recover(); r != nil {
			t.Fatalf("normal production clock must not panic: %v", r)
		}
	}()
	if err := ctrl.processHomeTask(context.Background(), policy.DesiredState{}); err != nil {
		t.Fatal(err)
	}
	if policyAPI.homeTaskClaims != 1 {
		t.Fatalf("expected one normal task claim, got %d", policyAPI.homeTaskClaims)
	}
}
