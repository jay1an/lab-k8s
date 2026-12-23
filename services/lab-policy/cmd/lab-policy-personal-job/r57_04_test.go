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
	testdb.Truncate(t, pg)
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
	_ = pg.UpdatePersonalImage(ctx, img.ID, map[string]any{"status": "checking", "digest": digest, "updated_at": time.Now().UTC()})
	if err := pg.EnsureProbeJob(ctx, img.ID, digest, model.PoolCPU, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	lease, err := pg.ClaimPersonalImageJob(ctx, "probe-worker", time.Minute, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	probeID := uuid.MustParse(lease["lease_id"].(string))
	if err := pg.SetPersonalImageJobNodesForLease(ctx, img.ID, "probe-worker", probeID, "probe", digest, []string{"node-a", "node-b"}, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	checks := []model.PersonalImageCheck{{Name: "probe", OK: true}}
	// Order is not meaningful, but the persisted set must match the current config.
	ok, err := pg.CommitPersonalImageJob(ctx, img.ID, "probe-worker", probeID, "probe", digest, true, checks, "", true, nil, []string{"node-b", "node-a"}, "", time.Now().UTC())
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
	firstLease, err := pg.ClaimPersonalImageJob(ctx, "prepare-old", ttl, now)
	if err != nil || firstLease == nil {
		t.Fatalf("first lease: %v %v", firstLease, err)
	}
	firstID := uuid.MustParse(firstLease["lease_id"].(string))
	if err := pg.SetPersonalImageJobNodesForLease(ctx, img.ID, "prepare-old", firstID, "prepare", digest, []string{"node-a", "node-b"}, now); err != nil {
		t.Fatal(err)
	}
	// Repeating approval must not replace the approver or reset this live lease.
	before, _ := pg.GetPersonalImageJob(ctx, img.ID, "prepare", digest, firstID.String(), now)
	if _, err := pg.ApprovePersonalImage(ctx, img.ID, uuid.New(), digest, "again", now); err != nil {
		t.Fatal(err)
	}
	after, _ := pg.GetPersonalImageJob(ctx, img.ID, "prepare", digest, firstID.String(), now)
	if before == nil || after == nil || before["lease_id"] != after["lease_id"] {
		t.Fatal("repeat approval changed live lease")
	}
	// Current config shrink is rejected and leaves the image recoverable.
	ok, err = pg.CommitPersonalImageJob(ctx, img.ID, "prepare-old", firstID, "prepare", digest, true, nil, "lab.local/personal@"+digest, true, []string{"node-a"}, []string{"node-a"}, "", now)
	if err != nil || ok {
		t.Fatalf("accepted shrunken config: %v %v", ok, err)
	}
	if early, err := pg.ClaimPersonalImageJob(ctx, "prepare-new", time.Minute, now.Add(ttl-time.Millisecond)); err != nil || early != nil {
		t.Fatalf("live lease reclaimed before expiry: %v %v", early, err)
	}
	// Expire the first lease, reclaim it, and prove the old worker cannot alter nodes or finish.
	now = now.Add(ttl + time.Millisecond)
	newLease, err := pg.ClaimPersonalImageJob(ctx, "prepare-new", time.Minute, now)
	if err != nil || newLease == nil {
		t.Fatalf("reclaim: %v %v", newLease, err)
	}
	newID := uuid.MustParse(newLease["lease_id"].(string))
	if firstID == newID {
		t.Fatal("reclaim reused the expired lease ID")
	}
	if err := pg.SetPersonalImageJobNodesForLease(ctx, img.ID, "prepare-old", firstID, "prepare", digest, []string{"node-a"}, now); err == nil {
		t.Fatal("old lease changed nodes after reclaim")
	}
	ok, err = pg.CommitPersonalImageJob(ctx, img.ID, "prepare-old", firstID, "prepare", digest, true, nil, "lab.local/personal@"+digest, true, []string{"node-a"}, []string{"node-a"}, "", now)
	if err != nil || ok {
		t.Fatalf("old lease committed: %v %v", ok, err)
	}
	// New lease with the exact two-node set and reversed result order succeeds.
	if err := pg.SetPersonalImageJobNodesForLease(ctx, img.ID, "prepare-new", newID, "prepare", digest, []string{"node-a", "node-b"}, now); err != nil {
		t.Fatal(err)
	}
	ok, err = pg.CommitPersonalImageJob(ctx, img.ID, "prepare-new", newID, "prepare", digest, true, nil, "lab.local/personal@"+digest, false, []string{"node-b", "node-a"}, []string{"node-a", "node-b"}, "", now)
	if err != nil || !ok {
		t.Fatalf("new lease commit: %v %v", ok, err)
	}
	p, _ := pg.GetPersonalImage(ctx, img.ID)
	if p.Status != "ready" || !p.Jupyter || p.ImageRef != "lab.local/personal@"+digest {
		t.Fatalf("final image: %+v", p)
	}
}
