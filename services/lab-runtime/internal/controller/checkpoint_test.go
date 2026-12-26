package controller

import (
	"context"
	"errors"
	"testing"
	"time"
)

type countingCheckpoints struct {
	MemoryStore
	writes int
	reject bool
}

func (c *countingCheckpoints) Save(ctx context.Context, state State) error {
	c.writes++
	if c.reject {
		return errors.New("write failed")
	}
	return c.MemoryStore.Save(ctx, state)
}

func TestCheckpointTracksEvidenceInsteadOfClock(t *testing.T) {
	ctx := t.Context()
	k := &fakeKube{pods: []map[string]any{podFor(testUID, "dev")}, applies: map[string]map[string]any{}}
	p := &fakePolicy{state: state(true)}
	ctrl := newController(t, k, p)
	checkpoints := &countingCheckpoints{}
	ctrl.Store = checkpoints
	tick := ctrl.now()
	ctrl.Now = func() time.Time { return tick }
	step := func(writes int) {
		t.Helper()
		tick = tick.Add(30 * time.Second)
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
		if checkpoints.writes != writes {
			t.Fatalf("saved %d times, expected %d", checkpoints.writes, writes)
		}
	}
	step(1)
	step(1)
	step(1)
	p.mu.Lock()
	reports := len(p.observations)
	p.state.Revision++
	p.mu.Unlock()
	if reports != 3 {
		t.Fatal("live observations must keep their heartbeat", reports)
	}
	step(2)
	k.mu.Lock()
	k.pods = []map[string]any{podFor("33333333-3333-4333-8333-333333333333", "dev")}
	k.mu.Unlock()
	step(3)
	step(3)
	k.mu.Lock()
	k.pods = nil
	k.mu.Unlock()
	step(4)
	step(5)
}

func TestCheckpointRetiresOnlyAfterFullInventory(t *testing.T) {
	ctx := t.Context()
	k := &fakeKube{failList: true, applies: map[string]map[string]any{}}
	desired := state(true)
	desired.Users[0].Workspaces = nil
	p := &fakePolicy{state: desired}
	ctrl := newController(t, k, p)
	seedOnePod(t, ctrl)
	count := func(want int) {
		t.Helper()
		current, err := ctrl.loadState(ctx)
		if err != nil || len(current.Observed) != want {
			t.Fatalf("want %d tracked, got %d err=%v", want, len(current.Observed), err)
		}
	}
	if _, err := ctrl.Reconcile(ctx); err == nil {
		t.Fatal("missing inventory error")
	}
	count(1)
	k.mu.Lock()
	k.failList = false
	k.pods = []map[string]any{podFor(testUID, "retained")}
	k.mu.Unlock()
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	count(1)
	k.mu.Lock()
	k.pods = nil
	k.mu.Unlock()
	if _, err := ctrl.Reconcile(ctx); err != nil {
		t.Fatal(err)
	}
	count(0)
	p.mu.Lock()
	defer p.mu.Unlock()
	if len(p.releaseBodies) != 0 || len(p.neverCreatedCalls) != 0 || len(p.observations) != 0 {
		t.Fatal("local cleanup attempted a reservation transition")
	}
}

func TestMemoryStoreCopiesNestedUIDs(t *testing.T) {
	ctx := t.Context()
	store := &MemoryStore{}
	before := State{Observed: map[string]Observed{testWS: {UID: testUID, Objects: map[string]ObservedObject{testUID: {UID: testUID}}}}}
	if err := store.Save(ctx, before); err != nil {
		t.Fatal(err)
	}
	delete(before.Observed[testWS].Objects, testUID)
	snapshot, err := store.Load(ctx)
	if err != nil || snapshot.Observed[testWS].Objects[testUID].UID != testUID {
		t.Fatal("caller changed a saved record", err)
	}
	delete(snapshot.Observed, testWS)
	snapshot, err = store.Load(ctx)
	if err != nil || snapshot.Observed[testWS].UID != testUID {
		t.Fatal("reader changed a saved record", err)
	}
}

func TestCheckpointRetriesFromLastSuccessfulWrite(t *testing.T) {
	ctx := t.Context()
	k := &fakeKube{pods: []map[string]any{podFor(testUID, "dev")}, applies: map[string]map[string]any{}}
	ctrl := newController(t, k, &fakePolicy{state: state(true)})
	store := &countingCheckpoints{reject: true}
	ctrl.Store = store
	if _, err := ctrl.Reconcile(ctx); err == nil {
		t.Fatal("missing save failure")
	}
	store.reject = false
	for range 2 {
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	got, err := store.Load(ctx)
	if err != nil || store.writes != 2 || got.Observed[testWS].UID != testUID {
		t.Fatalf("checkpoint not retried exactly once: writes=%d err=%v", store.writes, err)
	}
}

func TestCheckpointKeepsOutOfScopeAndUnattributedWorkloads(t *testing.T) {
	desired := state(true)
	owner := desired.Users[0]
	other := owner
	other.UserID, other.Namespace, other.Workspaces = "other", "other-ns", nil
	desired.Users = append(desired.Users, other)
	ctrl := Controller{PilotOwners: []string{other.UserID}}
	next := State{Observed: map[string]Observed{testWS: {UID: testUID}}}
	scan := ctrl.newObservationScan(desired, &next)
	scan.retireCheckpoints(&workloadInventory{})
	if len(next.Observed) != 1 {
		t.Fatal("temporary scope change retired checkpoint")
	}
	desired.Users = desired.Users[1:]
	scan = ctrl.newObservationScan(desired, &next)
	scan.retireCheckpoints(&workloadInventory{unknown: map[string]int{other.Namespace: 1}})
	scan.retireCheckpoints(&workloadInventory{canCreatePod: map[string]bool{testWS: true}})
	if len(next.Observed) != 1 {
		t.Fatal("ambiguous inventory retired checkpoint")
	}
}
