package controller

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/project"
)

func TestNewGenerationDoesNotReuseOldCachedUID(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	store := ctrl.Store.(*MemoryStore)
	if err := store.Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: "old-pod-uid", Name: "old-pod", BuildID: "old-build",
			ReservationID: "old-reservation", SpecRevision: 1, LastSeen: ctrl.Now()},
	}}); err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	for _, obs := range policyAPI.observations {
		if obs.UID == "old-pod-uid" {
			t.Fatalf("old cached UID was reported for the new generation: %+v", obs)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("new generation never-created releases = %d", len(policyAPI.neverCreatedCalls))
	}
	body := policyAPI.neverCreatedCalls[0]
	if body.BuildID != "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" ||
		body.ReservationID != "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb" {
		t.Fatalf("release used the old identity: %+v", body)
	}
}

func TestCurrentPodBlocksNewGenerationRelease(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{{
		"metadata": map[string]any{"name": "new-pod", "namespace": testNS, "uid": "new-pod-uid",
			"labels": map[string]any{
				project.WorkspaceIDLabel:     testWS,
				"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
				"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
				"lab.example/spec-revision":  "1",
			}},
		"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
		"status": map[string]any{"phase": "Running"},
	}}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	store := ctrl.Store.(*MemoryStore)
	_ = store.Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: "old-pod-uid", Name: "old-pod", BuildID: "old-build",
			ReservationID: "old-reservation", SpecRevision: 1},
	}})
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("a current pod must block release: %+v", policyAPI.neverCreatedCalls)
	}
}

func TestRejectedObservationErrorNamesBoundedReason(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{{
		"metadata": map[string]any{"name": "orphan-pod", "namespace": testNS, "uid": "orphan-uid",
			"labels": map[string]any{
				project.WorkspaceIDLabel:     "99999999-9999-4999-8999-999999999999",
				"lab.example/build-id":       "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
				"lab.example/reservation-id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
				"lab.example/spec-revision":  "1",
			}},
		"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
		"status": map[string]any{"phase": "Running"},
	}}}
	policyAPI := &fakePolicy{state: state(false), observationReject: []map[string]string{{
		"workspace_id": "99999999-9999-4999-8999-999999999999",
		"reason":       "reservation is RELEASED",
	}}}
	// It was current when Runtime took the snapshot. Policy determined
	// that the reservation had ended by the time it received the batch.
	policyAPI.state.Users[0].Workspaces[0].ID = "99999999-9999-4999-8999-999999999999"
	ctrl := newController(t, kubeAPI, policyAPI)
	_, err := ctrl.Reconcile(context.Background())
	if err == nil {
		t.Fatal("accepted/rejected mismatch must fail closed")
	}
	if !strings.Contains(err.Error(), "99999999-9999-4999-8999-999999999999") ||
		!strings.Contains(err.Error(), "reservation is RELEASED") ||
		strings.Contains(err.Error(), "runtime-test-token") {
		t.Fatalf("unhelpful or unsafe rejection error: %v", err)
	}
}

func TestLegacyCacheWithoutIdentityIsRecovered(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	_ = ctrl.Store.(*MemoryStore).Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: "legacy-uid", Name: "legacy-pod"},
	}})
	for i := 0; i < 2; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	for _, obs := range policyAPI.observations {
		if obs.UID == "legacy-uid" {
			t.Fatalf("legacy UID was reused for the current generation: %+v", obs)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 1 {
		t.Fatalf("legacy cache did not recover to a current never-created release: %d", len(policyAPI.neverCreatedCalls))
	}
}

func TestTerminalWorkspaceNotInDesiredDoesNotReportOldMissing(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}}
	desired := state(false)
	desired.Users[0].Workspaces = nil
	kubeAPI.pods = []map[string]any{podFor(testUID, "stale-pod")}
	policyAPI := &fakePolicy{state: desired}
	ctrl := newController(t, kubeAPI, policyAPI)
	_ = ctrl.Store.(*MemoryStore).Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: "historical-uid", Name: "historical-pod", BuildID: "old-build",
			ReservationID: "old-reservation", SpecRevision: 1},
	}})
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if ctrl.Stats().SkippedPods == 0 {
		t.Fatal("stale Pod should be counted for diagnostics")
	}
	for _, obs := range policyAPI.observations {
		if obs.UID == "historical-uid" || obs.UID == testUID {
			t.Fatalf("a terminal workspace absent from desired was reported missing: %+v", obs)
		}
	}
	if len(policyAPI.releaseBodies) != 0 || len(policyAPI.neverCreatedCalls) != 0 {
		t.Fatalf("terminal absent workspace must not be released: %+v %+v",
			policyAPI.releaseBodies, policyAPI.neverCreatedCalls)
	}
}

func TestOldObjectBlocksNewGenerationRelease(t *testing.T) {
	kubeAPI := &fakeKube{applies: map[string]map[string]any{}, pods: []map[string]any{{
		"metadata": map[string]any{"name": "old-pod", "namespace": testNS, "uid": "old-pod-uid",
			"labels": map[string]any{
				project.WorkspaceIDLabel:     testWS,
				"lab.example/build-id":       "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
				"lab.example/reservation-id": "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
				"lab.example/spec-revision":  "1",
			}},
		"spec":   map[string]any{"containers": []any{map[string]any{"name": "dev"}}},
		"status": map[string]any{"phase": "Running"},
	}}}
	policyAPI := &fakePolicy{state: state(false), neverCreatedRelease: true}
	ctrl := newController(t, kubeAPI, policyAPI)
	_ = ctrl.Store.(*MemoryStore).Save(context.Background(), State{Observed: map[string]Observed{
		testWS: {UID: "old-pod-uid", Name: "old-pod", BuildID: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
			ReservationID: "dddddddd-dddd-4ddd-8ddd-dddddddddddd", SpecRevision: 1},
	}})
	for i := 0; i < 3; i++ {
		if _, err := ctrl.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if len(policyAPI.neverCreatedCalls) != 0 || len(policyAPI.releaseBodies) != 0 {
		t.Fatalf("existing old object must block release: %+v %+v",
			policyAPI.neverCreatedCalls, policyAPI.releaseBodies)
	}
	policyAPI.mu.Lock()
	defer policyAPI.mu.Unlock()
	if len(policyAPI.observations) != 0 {
		t.Fatal("stale generation must not invalidate other members' reports")
	}
}
