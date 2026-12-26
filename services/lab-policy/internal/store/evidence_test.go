package store_test

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func obsFor(res *model.Reservation, uid, state string, at time.Time, scan uuid.UUID, complete bool) store.Observation {
	return store.Observation{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID,
		Namespace: model.NamespaceFor(res.SubjectID), BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, Kind: "pod", Name: "ws",
		ObjectUID: uid, State: state, Source: "kubernetes", ObservedAt: at,
		ScanID: scan, ListComplete: complete,
	}
}

func bindRes(t *testing.T, st *store.PG, res *model.Reservation) {
	t.Helper()
	_, err := st.RegisterBindingRevision(context.Background(), model.WorkspaceBinding{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID, TemplateID: uuid.New(),
		TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(res.SubjectID),
		Pool: res.Pool, Spec: res.Spec, ReservationID: res.ID, BuildID: res.BuildID,
		SpecRevision: res.SpecRevision, RegisteredAt: time.Now().UTC(),
		GPUNodeSelector:       map[string]string{"lab.example/gpu-model": "Tesla-T4"},
		GPUVisibleMemoryBytes: 16106127360, GPUWholeCard: true,
	})
	if err != nil {
		t.Fatalf("binding: %v", err)
	}
}

func mustObserve(t *testing.T, st *store.PG, o store.Observation) {
	t.Helper()
	accepted, rejected, _, err := st.RecordObservations(context.Background(), []store.Observation{o})
	if err != nil {
		t.Fatal(err)
	}
	if accepted != 1 || len(rejected) != 0 {
		t.Fatalf("observation rejected: %+v", rejected)
	}
}

// R3-L1: a foreign or unbound observation must not commit the reservation.
func TestForeignObservationCannotCommit(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	res, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	foreign := obsFor(res, "foreign", "running", time.Now().UTC(), uuid.New(), true)
	foreign.CoderUserID = uuid.New()
	foreign.Namespace = "unrelated"
	foreign.ReservationID = uuid.New()
	_, rejected, _, err := st.RecordObservations(ctx, []store.Observation{foreign})
	if err != nil {
		t.Fatal(err)
	}
	if len(rejected) == 0 {
		t.Fatal("foreign observation was accepted")
	}
	current, _ := st.GetReservation(ctx, res.ID)
	if current.State == model.ReservationCommitted {
		t.Fatal("foreign observation committed the reservation")
	}
}

// R3-L2: no evidence means conservative accounting, not a timer refund.
func TestUnknownStateDoesNotExpire(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	res, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	if n, err := st.ExpireReservations(ctx, time.Now().UTC().Add(11*time.Minute), 100); err != nil || n != 0 {
		t.Fatalf("sweep without evidence = %d, %v", n, err)
	}
	got, _ := st.GetReservation(ctx, res.ID)
	if got.State == model.ReservationExpired || got.State == model.ReservationReleased {
		t.Fatal("reservation refunded without authoritative evidence")
	}
	// Authoritative missing evidence releases it.
	mustObserve(t, st, obsFor(res, "pod-1", "missing", time.Now().UTC().Add(time.Second), uuid.New(), true))
	if n, err := st.ExpireReservations(ctx, time.Now().UTC().Add(2*time.Minute), 100); err != nil || n != 1 {
		t.Fatalf("sweep with evidence = %d, %v", n, err)
	}
	got, _ = st.GetReservation(ctx, res.ID)
	if got.State != model.ReservationReleased {
		t.Fatalf("state = %s", got.State)
	}
}

// R3-L4: a pending pod that disappears before it ever ran still returns capacity.
func TestPendingStopReleasesReservation(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	res, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	mustObserve(t, st, obsFor(res, "pod-1", "pending", time.Now().UTC().Add(time.Second), uuid.New(), true))
	scan := uuid.New()
	mustObserve(t, st, obsFor(res, "pod-1", "missing", time.Now().UTC().Add(2*time.Second), scan, true))
	ok, _, err := st.ReleaseInstance(ctx, store.ReleasedRequest{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID,
		Namespace: model.NamespaceFor(res.SubjectID), BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, ObjectUID: "pod-1",
		Reason: model.ReleaseStopped, ObservedAt: time.Now().UTC(), ScanID: scan,
	}, time.Now().UTC())
	if err != nil || !ok {
		t.Fatalf("pending stop: %v %v", ok, err)
	}
	got, _ := st.GetReservation(ctx, res.ID)
	if got.State != model.ReservationReleased {
		t.Fatalf("state = %s", got.State)
	}
}

// R3-L5: an old UID going missing must not release the current instance.
func TestWrongObjectCannotReleaseCurrentInstance(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	res, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, res.WorkspaceID, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	mustObserve(t, st, obsFor(res, "current", "running", time.Now().UTC().Add(time.Second), uuid.New(), true))
	oldScan := uuid.New()
	old := obsFor(res, "old", "missing", time.Now().UTC().Add(2*time.Second), oldScan, true)
	if n, rejected, _, err := st.RecordObservations(ctx, []store.Observation{old}); err != nil || n != 0 || len(rejected) != 1 {
		t.Fatalf("accepted old instance: n=%d rejected=%v err=%v", n, rejected, err)
	}
	var uid, state string
	if err := st.Pool().QueryRow(ctx, `SELECT object_uid,state FROM observations WHERE reservation_id=$1 AND name=$2`, res.ID, old.Name).Scan(&uid, &state); err != nil || uid != "current" || state != "running" {
		t.Fatalf("old message changed current observation: %q %q %v", uid, state, err)
	}
	// Asking to release the current UID with evidence for the old one fails.
	_, _, err := st.ReleaseInstance(ctx, store.ReleasedRequest{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID,
		Namespace: model.NamespaceFor(res.SubjectID), BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, ObjectUID: "current",
		Reason: model.ReleaseStopped, ObservedAt: time.Now().UTC(), ScanID: oldScan,
	}, time.Now().UTC())
	if err == nil {
		t.Fatal("old object evidence released the current instance")
	}
	got, _ := st.GetReservation(ctx, res.ID)
	if got.State == model.ReservationReleased {
		t.Fatal("current instance was released by a wrong object")
	}
}

// R3-L2 addendum: a running reservation is never swept on a timer.
func TestRunningReservationIsNotSwept(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	res, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	bindRes(t, st, res)
	mustObserve(t, st, obsFor(res, "pod-1", "running", time.Now().UTC().Add(time.Second), uuid.New(), true))
	if n, err := st.ExpireReservations(ctx, time.Now().UTC().Add(24*time.Hour), 100); err != nil || n != 0 {
		t.Fatalf("running reservation swept: %d %v", n, err)
	}
}

// R3-L3: a consumed use must not invalidate the already-approved instance.
func TestCurrentApprovedGPUStillAllowedAfterCommit(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, gpuTpl, _ := seedPools(t, st)
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, "member", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	if err := st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{
		CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true,
		Applied: 1, Revision: 1}, time.Now()); err != nil {
		t.Fatal(err)
	}
	admin := uuid.New()
	if _, err := st.EnsureSubject(ctx, admin, "admin", ""); err != nil {
		t.Fatal(err)
	}
	gpuSpec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: "test-t4-16gb"}
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard,
		Spec: gpuSpec, DurationSeconds: 3600, Reason: "gpu", Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin,
		ValidFrom: time.Now().UTC(), ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "ok",
		Now: time.Now().UTC()}); err != nil {
		t.Fatal(err)
	}
	res, d := admitFull(t, st, u, uuid.New(), gpuTpl, gpuSpec, uuid.New(), "create")
	if !d.Allow {
		t.Fatalf("admit: %v", d.Err)
	}
	bindRes(t, st, res)
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, res.WorkspaceID, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	dec, err := st.Decide(ctx, store.DecideInput{SubjectID: u, WorkspaceID: res.WorkspaceID,
		BuildID: *res.BuildID, ReservationID: res.ID, SpecRevision: res.SpecRevision,
		Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard,
		CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUs: 1, Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	if !dec.Allow {
		t.Fatalf("same approved instance rejected: %s %s", dec.Code, dec.Reason)
	}
}
