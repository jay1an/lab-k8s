package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func seedOnePod(t *testing.T, ctrl *Controller) {
	t.Helper()
	oldB := "22222222-2222-4222-8222-222222222222"
	_ = ctrl.Store.(*MemoryStore).Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: oldB, Name: "oldB", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
			ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1},
	}})
}

func TestUpgradeRecoversMissingPodFromPolicyAndReleasesOnce(t *testing.T) {
	oldA, oldB := "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(true), activePods: []policy.ActivePod{
		{Name: "oldA", UID: oldA, State: "running"}, {Name: "oldB", UID: oldB, State: "running"}}}
	accepted := 2
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 1
	seedOnePod(t, ctrl)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releaseBodies) != 1 {
		t.Fatalf("upgrade release = %+v", policyAPI.releaseBodies)
	}
	missing := map[string]bool{}
	for _, o := range policyAPI.observations {
		if o.State == "missing" {
			missing[o.UID] = true
		}
	}
	if !missing[oldA] || !missing[oldB] {
		t.Fatalf("recovered identity missing evidence = %+v", missing)
	}
	if policyAPI.activeQuery == "" {
		t.Fatal("active-pods was not queried")
	}
}

func TestActivePodsFailureOrMismatchPreservesReservation(t *testing.T) {
	for name, setup := range map[string]func(*fakePolicy){
		"failure":  func(p *fakePolicy) { p.activeErr = true },
		"mismatch": func(p *fakePolicy) { p.activeMismatch = true },
	} {
		t.Run(name, func(t *testing.T) {
			kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
			policyAPI := &fakePolicy{state: state(true)}
			setup(policyAPI)
			accepted := 1
			policyAPI.observationAccepted = &accepted
			ctrl := newController(t, kubeAPI, policyAPI)
			ctrl.ReleaseAfterMisses = 1
			seedOnePod(t, ctrl)
			if _, err := ctrl.Reconcile(context.Background()); err != nil {
				t.Fatal(err)
			}
			policyAPI.mu.Lock()
			defer policyAPI.mu.Unlock()
			if len(policyAPI.releaseBodies) != 0 {
				t.Fatalf("%s released: %+v", name, policyAPI.releaseBodies)
			}
		})
	}
}
