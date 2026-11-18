package store_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func neverReq(res *model.Reservation) store.NeverCreatedReleaseRequest {
	empty := []string{}
	return store.NeverCreatedReleaseRequest{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID,
		Namespace: model.NamespaceFor(res.SubjectID), BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, ScanID: uuid.New(),
		ListComplete: true, Pods: &empty, Controllers: &empty, Jobs: &empty,
		ObservedAt: time.Now().UTC(),
	}
}

func TestNeverCreatedReleaseRefundsOnceAndReplays(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	u := uuid.New()
	_, _ = st.EnsureSubject(ctx, u, "never-user", "")
	readyHome(t, st, u)
	res, d := admitFull(t, st, u, uuid.New(), cpuTpl, spec(2000, 4<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	req := neverReq(res)
	if ok, _, err := st.ReleaseNeverCreated(ctx, req, time.Now().UTC()); err != nil || !ok {
		t.Fatalf("release: %v %v", ok, err)
	}
	acct, err := st.GetAccount(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	if acct.Reserved.CPUMillicores != 0 || acct.Reserved.MemoryBytes != 0 || acct.Reserved.Workspaces != 0 {
		t.Fatalf("reserved not refunded: %+v", acct.Reserved)
	}
	if ok, _, err := st.ReleaseNeverCreated(ctx, req, time.Now().UTC()); err != nil || !ok {
		t.Fatalf("replay: %v %v", ok, err)
	}
	acct, _ = st.GetAccount(ctx, u)
	if acct.Reserved.CPUMillicores != 0 {
		t.Fatalf("replay refunded twice: %+v", acct.Reserved)
	}
}

func TestNeverCreatedReleaseRejectsWrongAndEvidenceAndCommitted(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	u := uuid.New()
	_, _ = st.EnsureSubject(ctx, u, "never-user2", "")
	readyHome(t, st, u)
	res, d := admitFull(t, st, u, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bad := neverReq(res)
	bad.CoderUserID = uuid.New()
	if _, _, err := st.ReleaseNeverCreated(ctx, bad, time.Now().UTC()); err == nil {
		t.Fatal("wrong owner accepted")
	}
	bad = neverReq(res)
	bad.BuildID = uuid.New()
	if _, _, err := st.ReleaseNeverCreated(ctx, bad, time.Now().UTC()); err == nil {
		t.Fatal("stale build accepted")
	}
	missing := neverReq(res)
	missing.ListComplete = false
	if _, _, err := st.ReleaseNeverCreated(ctx, missing, time.Now().UTC()); err == nil {
		t.Fatal("incomplete list accepted")
	}
	bindRes(t, st, res)
	mustObserve(t, st, obsFor(res, "pod-old", "missing", time.Now().UTC(), uuid.New(), true))
	if _, _, err := st.ReleaseNeverCreated(ctx, neverReq(res), time.Now().UTC()); err == nil {
		t.Fatal("reservation with object evidence released")
	}
}

func TestNeverCreatedReleaseConcurrentOnlyOnce(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	u := uuid.New()
	_, _ = st.EnsureSubject(ctx, u, "never-user3", "")
	readyHome(t, st, u)
	res, d := admitFull(t, st, u, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	req := neverReq(res)
	var wg sync.WaitGroup
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); _, _, _ = st.ReleaseNeverCreated(ctx, req, time.Now().UTC()) }()
	}
	wg.Wait()
	acct, _ := st.GetAccount(ctx, u)
	if acct.Reserved.CPUMillicores != 0 {
		t.Fatalf("double refund: %+v", acct.Reserved)
	}
	var state string
	if err := st.Pool().QueryRow(ctx, `SELECT state FROM reservations WHERE id=$1`, res.ID).Scan(&state); err != nil {
		t.Fatal(err)
	}
	if state != "RELEASED" {
		t.Fatalf("state = %s", state)
	}
}
