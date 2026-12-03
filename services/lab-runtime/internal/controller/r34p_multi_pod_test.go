package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

func TestMultipleObservedPodsMissingReleaseReservation(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(true)}
	accepted := 2
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 2
	old1 := "11111111-1111-4111-8111-111111111111"
	old2 := "22222222-2222-4222-8222-222222222222"
	ctrl.Store.(*MemoryStore).Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: old2, Name: "ws-new", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
			ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1,
			Objects: map[string]ObservedObject{
				old1: {UID: old1, Name: "ws-old", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1},
				old2: {UID: old2, Name: "ws-new", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1},
			}},
	}})
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatalf("reconcile %d: %v", i, err)
		}
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releaseBodies) != 1 || policyAPI.releaseBodies[0].ObjectUID != old2 {
		t.Fatalf("release = %+v", policyAPI.releaseBodies)
	}
	missing := map[string]bool{}
	for _, o := range policyAPI.observations {
		if o.State == "missing" {
			missing[o.UID] = true
		}
	}
	if !missing[old1] || !missing[old2] {
		t.Fatalf("both vanished Pods must be reported missing: %+v", missing)
	}
}

func podFor(uid, name string) map[string]any {
	return map[string]any{
		"metadata": map[string]any{"name": name, "namespace": testNS, "uid": uid,
			"labels": map[string]any{project.WorkspaceIDLabel: testWS,
				"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
				"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
				"lab.example/spec-revision":  "1"}},
		"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
		"status": map[string]any{"phase": "Running"},
	}
}

func seedTwoPods(t *testing.T, ctrl *Controller) {
	t.Helper()
	old1, old2 := "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
	_ = ctrl.Store.(*MemoryStore).Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: old2, Name: "old2", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
			ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1,
			Objects: map[string]ObservedObject{
				old1: {UID: old1, Name: "old1", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1},
				old2: {UID: old2, Name: "old2", BuildID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", ReservationID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", SpecRevision: 1},
			}},
	}})
}

func TestLiveOldPodDoesNotRelease(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{podFor("22222222-2222-4222-8222-222222222222", "old2")}}
	policyAPI := &fakePolicy{state: state(true)}
	accepted := 1
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 1
	seedTwoPods(t, ctrl)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releaseBodies) != 0 {
		t.Fatalf("live old pod released: %+v", policyAPI.releaseBodies)
	}
	for _, o := range policyAPI.observations {
		if o.UID == "22222222-2222-4222-8222-222222222222" && o.State == "missing" {
			t.Fatal("live pod reported missing")
		}
	}
}

func TestReplacedPodDoesNotReleaseCurrent(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{podFor("33333333-3333-4333-8333-333333333333", "new3")}}
	policyAPI := &fakePolicy{state: state(true)}
	accepted := 1
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 1
	seedTwoPods(t, ctrl)
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releaseBodies) != 0 {
		t.Fatalf("replacement released current reservation: %+v", policyAPI.releaseBodies)
	}
}

func TestTwoLivePodsThenBothMissingRelease(t *testing.T) {
	old1, old2 := "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{podFor(old1, "old1"), podFor(old2, "old2")}}
	policyAPI := &fakePolicy{state: state(true)}
	accepted := 2
	policyAPI.observationAccepted = &accepted
	ctrl := newController(t, kubeAPI, policyAPI)
	ctrl.ReleaseAfterMisses = 1
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	state, _ := ctrl.Store.Load(context.Background())
	if len(state.Observed[testWS].Objects) != 2 {
		t.Fatalf("both live pods not retained: %+v", state.Observed)
	}
	kubeAPI.mu.Lock()
	kubeAPI.pods = nil
	kubeAPI.mu.Unlock()
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.releaseBodies) != 1 {
		t.Fatalf("release = %+v", policyAPI.releaseBodies)
	}
	missing := map[string]bool{}
	for _, o := range policyAPI.observations {
		if o.State == "missing" {
			missing[o.UID] = true
		}
	}
	if !missing[old1] || !missing[old2] {
		t.Fatalf("both missing not reported: %+v", missing)
	}
}
