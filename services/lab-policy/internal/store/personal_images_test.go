package store_test

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func startImage(t *testing.T, pg *store.PG, now time.Time) (*model.PersonalImage, artifact.Receipt) {
	t.Helper()
	ctx := context.Background()
	owner := uuid.New()
	if _, err := pg.EnsureSubject(ctx, owner, "upload-test", ""); err != nil {
		t.Fatal(err)
	}
	p, err := pg.CreatePersonalImage(ctx, store.PersonalImageCreateInput{
		OwnerID: owner, Name: "CPU", Pool: model.PoolCPU, Source: "upload", SizeBytes: 5, AllowPublic: true, Now: now})
	if err != nil {
		t.Fatal(err)
	}
	return p, artifact.Receipt{ID: p.ID, Status: "verified", SizeBytes: p.SizeBytes, Offset: p.SizeBytes,
		Digest: "sha256:" + strings.Repeat("a", 64), Checks: []model.PersonalImageCheck{{Name: "static", OK: true}}}
}

func TestPersonalConcurrentClaimsAndWithdrawal(t *testing.T) {
	pg := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC().Truncate(time.Microsecond)
	p, r := startImage(t, pg, now)
	checked, err := pg.RecordArtifact(ctx, p, r, now)
	if err != nil {
		t.Fatal(err)
	}
	type result struct {
		lease *store.ImageLease
		err   error
	}
	ready := make(chan struct{})
	claims := make(chan result, 2)
	for _, name := range []string{"first", "second"} {
		go func() {
			<-ready
			l, err := pg.ClaimPersonalImageJob(ctx, name, []string{"node"}, time.Minute, now)
			claims <- result{l, err}
		}()
	}
	close(ready)
	var active *store.ImageLease
	for i := 0; i < 2; i++ {
		claim := <-claims
		if claim.err != nil {
			t.Fatal(claim.err)
		}
		if claim.lease != nil {
			if active != nil {
				t.Fatal("two workers received a lease")
			}
			active = claim.lease
		}
	}
	if active == nil {
		t.Fatal("no claimant")
	}
	repeated, err := pg.RecordArtifact(ctx, checked, r, now)
	if err != nil || checked.RowVersion != repeated.RowVersion {
		t.Fatalf("identical refresh changed image: %v", err)
	}
	getLease := func() error {
		_, err := pg.GetPersonalImageJob(ctx, p.ID, "probe", r.Digest, active.LeaseID.String(), now)
		return err
	}
	if err = getLease(); err != nil {
		t.Fatal(err)
	}
	if ok, err := pg.CommitPersonalImageJob(ctx, *active, store.ImageJobResult{OK: true}, now); err != nil || ok {
		t.Fatalf("probe without checks: %t %v", ok, err)
	}
	closed, err := pg.ClosePersonalImage(ctx, checked, store.WithdrawImage, "cancel", now)
	if err != nil || closed.Status != "revoked" {
		t.Fatalf("withdrawal: %v %v", closed, err)
	}
	if getLease() == nil {
		t.Fatal("withdrew image but still served its lease")
	}
	if ok, err := pg.CommitPersonalImageJob(ctx, *active, store.ImageJobResult{OK: true, Checks: r.Checks}, now); err != nil || ok {
		t.Fatalf("stale worker commit: %t %v", ok, err)
	}
	if l, err := pg.ClaimPersonalImageJob(ctx, "third", []string{"node"}, time.Minute, now.Add(time.Hour)); err != nil || l != nil {
		t.Fatalf("withdrawn job reclaimed: %v %v", l, err)
	}
	if retry, err := pg.RecordArtifact(ctx, checked, r, now); err != nil || retry.Status != "revoked" || retry.Reason != "cancel" {
		t.Fatalf("stale receipt: %v %v", retry, err)
	}
}

func TestPersonalImageTransactionAndRetry(t *testing.T) {
	pg := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC().Truncate(time.Microsecond)
	p, r := startImage(t, pg, now)
	// Simulate a queue write failure. Neither the new digest nor progress
	// may be committed independently from the new probe.
	if _, err := pg.Pool().Exec(ctx, `ALTER TABLE personal_image_jobs ADD CONSTRAINT fail_jobs CHECK (false)`); err != nil {
		t.Fatal(err)
	}
	if _, err := pg.RecordArtifact(ctx, p, r, now); err == nil {
		t.Fatal("queue error ignored")
	}
	if read, err := pg.GetPersonalImage(ctx, p.ID); err != nil || read.RowVersion != p.RowVersion || read.Offset != 0 || read.Digest != "" {
		t.Fatalf("orphaned verified artifact: %v %v", read, err)
	}
	if _, err := pg.Pool().Exec(ctx, `ALTER TABLE personal_image_jobs DROP CONSTRAINT fail_jobs`); err != nil {
		t.Fatal(err)
	}
	first, err := pg.RecordArtifact(ctx, p, r, now)
	if err != nil {
		t.Fatal(err)
	}
	lease, err := pg.ClaimPersonalImageJob(ctx, "probe", []string{"a"}, time.Minute, now)
	if err != nil || lease == nil {
		t.Fatal("missing probe", err)
	}
	if ok, err := pg.CommitPersonalImageJob(ctx, *lease, store.ImageJobResult{Reason: "probe failed"}, now); err != nil || !ok {
		t.Fatalf("failure commit %t %v", ok, err)
	}
	failed, err := pg.GetPersonalImage(ctx, p.ID)
	if err != nil || failed.Status != "failed" {
		t.Fatalf("failure: %v %v", failed, err)
	}
	retried, err := pg.RetryArtifact(ctx, failed, r, now)
	if err != nil || retried.Status != "checking" || retried.Offset != retried.SizeBytes || retried.AllowPublic {
		t.Fatalf("retry: %v %v", retried, err)
	}
	if _, err := pg.RetryArtifact(ctx, failed, r, now); err == nil {
		t.Fatal("stale retry succeeded")
	}
	// The old and new states have the *same* status, digest and timestamp.
	// An older response must not overwrite the new attempt.
	late := r
	late.Status, late.Reason = "failed", "late response"
	got, err := pg.RecordArtifact(ctx, first, late, now)
	if err != nil || got.Status != "checking" || got.RowVersion != retried.RowVersion {
		t.Fatalf("late failure applied to new attempt: %v %v", got, err)
	}
	next, err := pg.ClaimPersonalImageJob(ctx, "probe", []string{"b"}, time.Minute, now)
	if err != nil || next == nil || next.LeaseID == lease.LeaseID || next.Nodes[0] != "b" {
		t.Fatalf("retry job: %v %v", next, err)
	}
}

func TestPersonalPrepareRequiresReviewedDigestAtEveryStep(t *testing.T) {
	pg := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	p, r := startImage(t, pg, now)
	if _, err := pg.RecordArtifact(ctx, p, r, now); err != nil {
		t.Fatal(err)
	}
	claim := func() *store.ImageLease {
		l, err := pg.ClaimPersonalImageJob(ctx, "worker", []string{"a"}, time.Minute, now)
		if err != nil {
			t.Fatal(err)
		}
		return l
	}
	probe := claim()
	if probe == nil {
		t.Fatal("missing probe")
	}
	if ok, err := pg.CommitPersonalImageJob(ctx, *probe, store.ImageJobResult{OK: true, Checks: r.Checks}, now); err != nil || !ok {
		t.Fatalf("probe: %v %v", ok, err)
	}
	if _, err := pg.ApprovePersonalImage(ctx, p.ID, uuid.New(), r.Digest, "verified", now); err != nil {
		t.Fatal(err)
	}
	setApproval := func(value string) {
		t.Helper()
		if _, err := pg.Pool().Exec(ctx, `UPDATE personal_images SET approved_digest=$1 WHERE id=$2`, value, p.ID); err != nil {
			t.Fatal(err)
		}
	}
	setApproval("")
	if claim() != nil {
		t.Fatal("unapproved prepare lease granted")
	}
	setApproval(r.Digest)
	prepare := claim()
	if prepare == nil {
		t.Fatal("missing prepare")
	}
	setApproval("sha256:" + strings.Repeat("c", 64))
	if _, err := pg.GetPersonalImageJob(ctx, p.ID, "prepare", r.Digest, prepare.LeaseID.String(), now); err == nil {
		t.Fatal("unapproved lease served")
	}
	proof := store.ImageJobResult{OK: true, Nodes: []string{"a"}, ImageRef: "lab.local/personal@" + r.Digest}
	if ok, err := pg.CommitPersonalImageJob(ctx, *prepare, proof, now); err != nil || ok {
		t.Fatalf("wrong approval: %v %v", ok, err)
	}
	setApproval(r.Digest)
	if ok, err := pg.CommitPersonalImageJob(ctx, *prepare, proof, now); err != nil || !ok {
		t.Fatalf("prepare: %v %v", ok, err)
	}
	pending, err := pg.GetPersonalImage(ctx, p.ID)
	if err != nil || !pending.WorkspaceReady() {
		t.Fatal("unusable approved image", err)
	}
	stranger := uuid.New()
	if rows, err := pg.WorkspacePersonalImages(ctx, stranger); err != nil || len(rows) != 0 {
		t.Fatal("private image leaked", err)
	}
	published, err := pg.PublishPersonalImage(ctx, pending, r.Digest, "publish", now)
	if err != nil || !published.WorkspaceReady() {
		t.Fatal("publication", err)
	}
	if rows, err := pg.WorkspacePersonalImages(ctx, stranger); err != nil || len(rows) != 1 {
		t.Fatal("no public image", err)
	}
	if _, err = pg.ClosePersonalImage(ctx, pending, store.WithdrawImage, "late withdrawal", now); err == nil {
		t.Fatal("late withdrawal overrode publication")
	}
	if _, err = pg.ClosePersonalImage(ctx, published, store.RevokeImage, "retired", now); err != nil {
		t.Fatal(err)
	}
	if rows, err := pg.WorkspacePersonalImages(ctx, stranger); err != nil || len(rows) != 0 {
		t.Fatal("revoked image leaked", err)
	}
}
