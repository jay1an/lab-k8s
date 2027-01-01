package store_test

import (
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// Exercise both the job-only and shared approvals, at dispatch and once a
// real job identity has been bound. The approval is the same in every call.
func (x *trainingTest) confirmTrainingRevocation(grant, actor uuid.UUID, now time.Time) {
	x.Helper()
	type effects struct {
		revoked bool
		version int64
		events  int
		job     string
	}
	snapshot := func() effects {
		x.Helper()
		var e effects
		x.check(x.st.Pool().QueryRow(x.ctx, `
			SELECT g.revoked_at IS NOT NULL, l.revision, count(a.id),
			       coalesce(max(a.old_state->>'training_id'),'')
			FROM grants g JOIN ledger l ON l.coder_user_id=g.subject_id
			LEFT JOIN audit_events a ON a.grant_id=g.id AND a.action='grant.revoke'
			WHERE g.id=$1 GROUP BY g.revoked_at,l.revision`, grant).
			Scan(&e.revoked, &e.version, &e.events, &e.job))
		return e
	}
	before := snapshot()
	if before.revoked || before.events != 0 {
		x.Fatal("grant already revoked")
	}
	in := store.RevokeInput{GrantID: grant, ActorID: actor, Reason: "end", Now: now}
	other := uuid.New()
	for _, stale := range []*uuid.UUID{nil, &other} {
		in.StopTrainingID = stale
		_, err := x.st.RevokeGrant(x.ctx, in)
		var conflict *model.Error
		if !errors.As(err, &conflict) || conflict.Code != model.CodeConflict || conflict.Details["reason"] != "grant_training_changed" {
			x.Fatalf("stale revocation did not protect training: %v", err)
		}
		if snapshot() != before {
			x.Fatal("stale confirmation changed the grant, ledger or audit")
		}
	}
	in.StopTrainingID = &x.id
	for range 2 {
		g, err := x.st.RevokeGrant(x.ctx, in)
		x.check(err)
		if g.StateAt(now) != model.GrantRevoked || snapshot() != (effects{true, before.version + 1, 1, x.id.String()}) {
			x.Fatal("expected one revocation, ledger revision and record of the exact run")
		}
	}
}

func TestGrantCannotStopAnEndedOrUnrelatedTraining(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	g := x.jobGrant(admin, 1800)
	other := uuid.New()
	_, err := x.st.RevokeGrant(x.ctx, store.RevokeInput{GrantID: g.ID, ActorID: admin, StopTrainingID: &other, Reason: "stop", Now: x.now})
	var conflict *model.Error
	if !errors.As(err, &conflict) || conflict.Code != model.CodeConflict {
		t.Fatalf("stale stop request accepted: %v", err)
	}
	x.spec.ApprovalID = &g.ID
	x.queue()
	x.poll("starting")
}

func TestTrainingDispatchAndRevocationSerialize(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	g := x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &g.ID
	x.queue()

	// Whichever owner transaction wins, an administrator who saw an
	// unused grant must never interrupt a training that actually started.
	start := make(chan struct{})
	result := make(chan error, 1)
	go func() {
		<-start
		_, err := x.st.RevokeGrant(x.ctx, store.RevokeInput{
			GrantID: g.ID, ActorID: admin, Reason: "unused grant", Now: x.now,
		})
		result <- err
	}()
	close(start)
	plans, err := x.st.PollTraining(x.ctx, x.scope, x.now)
	revocation := <-result
	x.check(err)
	if len(plans) == 0 {
		x.check(revocation)
		row, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
		x.check(err)
		if row.Status != "cancelled" || row.Reason != "access_changed" {
			t.Fatalf("withdrawal must cancel before dispatch: %s %s", row.Status, row.Reason)
		}
		x.balance(0, 0, 1)
		return
	}
	var conflict *model.Error
	if !errors.As(revocation, &conflict) || conflict.Code != model.CodeConflict {
		t.Fatalf("revoked a job despite the dispatch: %v", revocation)
	}
	x.poll("starting")
	x.balance(1000, 1, 0)
}
