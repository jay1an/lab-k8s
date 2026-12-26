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

func evidenceSubject(t *testing.T, count int) (*store.PG, []*model.Reservation) {
	t.Helper()
	st := newStore(t)
	template, _, _ := seedPools(t, st)
	owner := uuid.New()
	if _, err := st.EnsureSubject(t.Context(), owner, "evidence-test", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, owner)
	out := make([]*model.Reservation, count)
	for i := range out {
		res, d := admitFull(t, st, owner, uuid.New(), template, spec(1000, 1<<30), uuid.New(), "start")
		if !d.Allow {
			t.Fatal(d.Err)
		}
		bindRes(t, st, res)
		out[i] = res
	}
	return st, out
}

func TestEvidenceReleaseIsSpecificToTheStoppedPod(t *testing.T) {
	st, rows := evidenceSubject(t, 1)
	r := rows[0]
	ctx := t.Context()
	at := time.Now().UTC()
	mustObserve(t, st, obsFor(r, "old", "running", at, uuid.New(), true))
	mustObserve(t, st, obsFor(r, "new", "running", at.Add(time.Second), uuid.New(), true))
	for _, stale := range []store.Observation{
		obsFor(r, "old", "missing", at.Add(2*time.Second), uuid.New(), true),
		obsFor(r, "old", "missing", at.Add(time.Second), uuid.New(), true),
		obsFor(r, "new", "failed", at.Add(2*time.Second), uuid.New(), false),
	} {
		if n, rej, _, err := st.RecordObservations(ctx, []store.Observation{stale}); err != nil || n != 0 || len(rej) != 1 {
			t.Errorf("invalid terminal report changed a replacement: %s %s accepted=%d rej=%+v err=%v", stale.ObjectUID, stale.State, n, rej, err)
		}
	}
	if n, err := st.ExpireReservations(ctx, at.Add(3*time.Second), 1); err != nil || n != 0 {
		t.Fatalf("replacement lost capacity: %d %v", n, err)
	}
	scan := uuid.New()
	mustObserve(t, st, obsFor(r, "new", "missing", at.Add(4*time.Second), scan, true))
	ok, first, err := st.ReleaseInstance(ctx, releaseReq(r, "new", scan), at.Add(5*time.Second))
	if !ok || err != nil {
		t.Fatal("valid stop", err)
	}
	ok, replay, err := st.ReleaseInstance(ctx, releaseReq(r, "new", uuid.New()), at.Add(6*time.Second))
	if !ok || err != nil || first.ReleasedAt == nil || replay.ReleasedAt == nil || !first.ReleasedAt.Equal(*replay.ReleasedAt) || first.ReleaseReason != model.ReleaseStopped {
		t.Error("release replay did not match the stored receipt", err)
	}
	// Starting the next generation may consume the same row in the
	// observation table. The audit receipt still identifies the old UID.
	if _, err := st.Pool().Exec(ctx, `UPDATE observations SET reservation_id=$1,object_uid='future' WHERE reservation_id=$2`, uuid.New(), r.ID); err != nil {
		t.Fatal(err)
	}
	if ok, _, err := st.ReleaseInstance(ctx, releaseReq(r, "new", uuid.New()), at.Add(7*time.Second)); !ok || err != nil {
		t.Error("stored release receipt unavailable", err)
	}
	if ok, _, err := st.ReleaseInstance(ctx, releaseReq(r, "old", scan), at.Add(7*time.Second)); ok || err == nil {
		t.Error("acknowledged a different pod")
	}
	if ok, _, err := st.ReleaseNeverCreated(ctx, neverReq(r), at.Add(8*time.Second)); ok || err == nil {
		t.Error("acknowledged a different release path")
	}
}

func TestEvidenceSweepLimitCountsOnlyEligibleReservations(t *testing.T) {
	st, rows := evidenceSubject(t, 2)
	at := time.Now().UTC()
	live := obsFor(rows[0], "active", "running", at, uuid.New(), true)
	live.Name = "replacement"
	mustObserve(t, st, live)
	for _, r := range rows {
		mustObserve(t, st, obsFor(r, "gone", "missing", at.Add(time.Second), uuid.New(), true))
	}
	if n, err := st.ExpireReservations(t.Context(), at.Add(2*time.Second), 1); err != nil || n != 1 {
		t.Fatalf("eligible reservation starved: %d %v", n, err)
	}
	for i, r := range rows {
		got, err := st.GetReservation(t.Context(), r.ID)
		if err != nil || (got.State == model.ReservationReleased) != (i == 1) {
			t.Fatalf("reservation %d: %v %+v", i, err, got)
		}
	}
}

// Hold the owner row until two sweepers have both selected the same
// candidate. No timing assumptions about when a goroutine reaches PostgreSQL.
func TestEvidenceSweepRechecksUnderOwnerLock(t *testing.T) {
	for _, change := range []bool{true, false} {
		name := "overlap"
		if change {
			name = "newer_evidence"
		}
		t.Run(name, func(t *testing.T) {
			st, rows := evidenceSubject(t, 1)
			r := rows[0]
			at := time.Now().UTC()
			mustObserve(t, st, obsFor(r, "pod", "missing", at, uuid.New(), true))
			ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
			defer cancel()
			lock, err := st.Pool().Begin(ctx)
			if err != nil {
				t.Fatal(err)
			}
			defer lock.Rollback(ctx)
			if _, err := lock.Exec(ctx, "SELECT 1 FROM subjects WHERE coder_user_id=$1 FOR UPDATE", r.SubjectID); err != nil {
				t.Fatal(err)
			}
			var wg sync.WaitGroup
			var totals [2]int
			var failures [2]error
			for i := range totals {
				wg.Go(func() { totals[i], failures[i] = st.ExpireReservations(ctx, at.Add(time.Minute), 1) })
			}
			for {
				var blocked int
				if err := lock.QueryRow(ctx, `SELECT count(DISTINCT w.pid)
					FROM pg_locks w JOIN pg_locks held ON held.pid=w.pid
					WHERE NOT w.granted AND held.relation='subjects'::regclass`).Scan(&blocked); err != nil {
					t.Fatal(err)
				}
				if blocked == 2 {
					break
				}
				time.Sleep(time.Millisecond)
			}
			if change {
				// Replay the write made by a newer successful observation
				// in the transaction that owns the subject lock.
				if _, err := lock.Exec(ctx, `UPDATE observations SET state='succeeded',observed_at=$2,scan_id=$3
					WHERE reservation_id=$1`, r.ID, at.Add(time.Second), uuid.New()); err != nil {
					t.Fatal(err)
				}
			}
			if err := lock.Commit(ctx); err != nil {
				t.Fatal(err)
			}
			wg.Wait()
			want := 1
			if change {
				want = 0
			}
			if failures[0] != nil || failures[1] != nil || totals[0]+totals[1] != want {
				t.Fatalf("got %v errors %v, want %d actual releases", totals, failures, want)
			}
			got, err := st.GetReservation(ctx, r.ID)
			if err != nil || (got.State == model.ReservationReleased) == change {
				t.Fatalf("unexpected final reservation: %+v %v", got, err)
			}
		})
	}
}

func TestEvidenceRollbackAndRetryRestoresOneGPU(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	st := newStore(t)
	in := singleGPUAdmission(t, st)
	result, d, err := st.AdmitWorkspace(ctx, in, nil)
	if err != nil || !d.Allow {
		t.Fatalf("admit: %v %v", err, d.Err)
	}
	r := result.Reservation
	at := time.Now().UTC()
	mustObserve(t, st, obsFor(r, "gpu", "running", at, uuid.New(), true))
	scan := uuid.New()
	mustObserve(t, st, obsFor(r, "gpu", "missing", at.Add(time.Second), scan, true))
	check := func(want int) {
		t.Helper()
		var available, releases int
		if err := st.Pool().QueryRow(ctx, `SELECT available,(SELECT count(*) FROM audit_events
			WHERE workspace_id=$1 AND action='reservation.release') FROM gpu_types WHERE type_id=$2`,
			r.WorkspaceID, in.Spec.GPUTypeID).Scan(&available, &releases); err != nil {
			t.Fatal(err)
		}
		account, err := st.GetAccount(ctx, r.SubjectID)
		if err != nil || available != want || releases != want || account.Reserved.GPUStandard != 0 || account.Usage.GPUStandard != int64(1-want) {
			t.Fatalf("want %d releases, cards=%d audits=%d account=%+v err=%v", want, available, releases, account, err)
		}
	}
	if _, err := st.Pool().Exec(ctx, `ALTER TABLE audit_events ADD CONSTRAINT block_release CHECK(action<>'reservation.release')`); err != nil {
		t.Fatal(err)
	}
	if ok, _, err := st.ReleaseInstance(ctx, releaseReq(r, "gpu", scan), at.Add(2*time.Second)); ok || err == nil {
		t.Fatal("audit failure ignored")
	}
	check(0)
	if _, err := st.Pool().Exec(ctx, "ALTER TABLE audit_events DROP CONSTRAINT block_release"); err != nil {
		t.Fatal(err)
	}
	if n, err := singleConnection(t, st).ExpireReservations(ctx, at.Add(time.Minute), 1); err != nil || n != 1 {
		t.Fatal("sweep", n, err)
	}
	if ok, _, err := st.ReleaseInstance(ctx, releaseReq(r, "gpu", scan), at.Add(2*time.Minute)); !ok || err != nil {
		t.Fatal("lost response retry", err)
	}
	check(1)
}
