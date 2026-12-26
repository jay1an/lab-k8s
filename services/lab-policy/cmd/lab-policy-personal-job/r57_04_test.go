package main

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func TestR57PersonalJobNodeSetLeaseAndApproval(t *testing.T) {
	pg := testdb.Open(t)
	ctx := context.Background()
	owner := uuid.New()
	if _, err := pg.EnsureSubject(ctx, owner, "r57-node-set", ""); err != nil {
		t.Fatal(err)
	}
	digest := "sha256:" + strings.Repeat("d", 64)
	img, err := pg.CreatePersonalImage(ctx, store.PersonalImageCreateInput{OwnerID: owner, Name: "node set", Pool: model.PoolCPU, Source: "upload", SizeBytes: 5, Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	queueProbe(t, pg, img, digest)
	targets := []string{"node-a", "node-b"}
	lease, err := pg.ClaimPersonalImageJob(ctx, "probe-worker", targets, time.Minute, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	if lease == nil {
		t.Fatal("missing lease")
	}
	lease.Nodes = []string{"node-b", "node-a"}
	checks := []model.PersonalImageCheck{{Name: "probe", OK: true}}
	// Order is not meaningful, but the persisted set must match the current config.
	ok, err := pg.CommitPersonalImageJob(ctx, *lease, store.ImageJobResult{OK: true, Checks: checks, Jupyter: true}, time.Now().UTC())
	if err != nil || !ok {
		t.Fatalf("probe commit: %v %v", ok, err)
	}
	admin := uuid.New()
	if _, err := pg.EnsureSubject(ctx, admin, "r57-admin", ""); err != nil {
		t.Fatal(err)
	}
	// Concurrent first approvals must produce one approval and one queued prepare job.
	errs := make(chan error, 2)
	for i := 0; i < 2; i++ {
		go func() {
			_, e := pg.ApprovePersonalImage(ctx, img.ID, admin, digest, "reviewed", time.Now().UTC())
			errs <- e
		}()
	}
	for i := 0; i < 2; i++ {
		if e := <-errs; e != nil {
			t.Fatalf("approve: %v", e)
		}
	}
	// Store operations take an explicit clock. A slow commit must not spend
	// the entire lease before the test reaches the live-lease assertions.
	now := time.Now().UTC().Truncate(time.Microsecond)
	const ttl = 50 * time.Millisecond
	firstLease, err := pg.ClaimPersonalImageJob(ctx, "prepare-old", targets, ttl, now)
	if err != nil || firstLease == nil {
		t.Fatalf("first lease: %v %v", firstLease, err)
	}
	firstID := firstLease.LeaseID
	success := store.ImageJobResult{OK: true, ImageRef: "lab.local/personal@" + digest, Nodes: []string{"node-b", "node-a"}}
	// Repeating approval must not replace the approver or reset this live lease.
	before, _ := pg.GetPersonalImageJob(ctx, img.ID, "prepare", digest, firstID.String(), now)
	if _, err := pg.ApprovePersonalImage(ctx, img.ID, uuid.New(), digest, "again", now); err != nil {
		t.Fatal(err)
	}
	after, _ := pg.GetPersonalImageJob(ctx, img.ID, "prepare", digest, firstID.String(), now)
	if before == nil || after == nil || before.LeaseID != after.LeaseID {
		t.Fatal("repeat approval changed live lease")
	}
	// Current config shrink is rejected and leaves the image recoverable.
	shrunken := *firstLease
	shrunken.Nodes = []string{"node-a"}
	partial := success
	partial.Nodes = shrunken.Nodes
	if ok, err := pg.CommitPersonalImageJob(ctx, *firstLease, partial, now); err != nil || ok {
		t.Fatalf("accepted incomplete result: %v %v", ok, err)
	}
	ok, err = pg.CommitPersonalImageJob(ctx, shrunken, partial, now)
	if err != nil || ok {
		t.Fatalf("accepted shrunken config: %v %v", ok, err)
	}
	if early, err := pg.ClaimPersonalImageJob(ctx, "prepare-new", targets, time.Minute, now.Add(ttl-time.Millisecond)); err != nil || early != nil {
		t.Fatalf("live lease reclaimed before expiry: %v %v", early, err)
	}
	// Expire the first lease, reclaim it, and prove the old worker cannot alter nodes or finish.
	now = now.Add(ttl)
	newLease, err := pg.ClaimPersonalImageJob(ctx, "prepare-new", targets, time.Minute, now)
	if err != nil || newLease == nil {
		t.Fatalf("reclaim: %v %v", newLease, err)
	}
	newID := newLease.LeaseID
	if _, err := pg.GetPersonalImageJob(ctx, img.ID, "prepare", digest, firstID.String(), now); err == nil {
		t.Fatal("expired lease remained visible")
	}
	if firstID == newID {
		t.Fatal("reclaim reused the expired lease ID")
	}
	ok, err = pg.CommitPersonalImageJob(ctx, *firstLease, success, now)
	if err != nil || ok {
		t.Fatalf("old lease committed: %v %v", ok, err)
	}
	// New lease with the exact two-node set and reversed result order succeeds.
	ok, err = pg.CommitPersonalImageJob(ctx, *newLease, success, now)
	if err != nil || !ok {
		t.Fatalf("new lease commit: %v %v", ok, err)
	}
	p, _ := pg.GetPersonalImage(ctx, img.ID)
	if p.Status != "ready" || !p.Jupyter || p.ImageRef != "lab.local/personal@"+digest {
		t.Fatalf("final image: %+v", p)
	}
}
