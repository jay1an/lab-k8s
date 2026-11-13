package store_test

import (
	"context"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

// newStore binds the suite to an isolated scratch PostgreSQL schema.
func newStore(t *testing.T) *store.PG {
	t.Helper()
	st := testdb.Open(t)
	testdb.Truncate(t, st)
	return st
}

func seedPools(t *testing.T, st *store.PG) (cpuTpl, gpuTpl, premiumTpl uuid.UUID) {
	t.Helper()
	ctx := context.Background()
	cpuTpl, gpuTpl, premiumTpl = uuid.New(), uuid.New(), uuid.New()
	pools := []model.Pool{
		{ID: model.PoolCPU, DisplayName: "CPU Pool", Open: true, GPUModel: "none",
			RequiresApprovalFor: []model.Tier{}},
		{ID: model.PoolGPUStandard, DisplayName: "Standard GPU Pool", Open: true, GPUModel: "Tesla T4",
			RequiresApprovalFor: []model.Tier{model.TierBasic}},
		{ID: model.PoolGPUPremium, DisplayName: "Premium GPU Pool", Open: false,
			ClosedReason: "no premium hardware", GPUModel: "none",
			RequiresApprovalFor: []model.Tier{model.TierBasic, model.TierGPU}},
	}
	for _, p := range pools {
		if err := st.EnsurePool(ctx, p); err != nil {
			t.Fatalf("pool: %v", err)
		}
	}
	if err := st.MapTemplate(ctx, cpuTpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	if err := st.MapTemplate(ctx, gpuTpl, model.PoolGPUStandard); err != nil {
		t.Fatal(err)
	}
	if err := st.MapTemplate(ctx, premiumTpl, model.PoolGPUPremium); err != nil {
		t.Fatal(err)
	}
	return
}

func readyHome(t *testing.T, st *store.PG, id uuid.UUID) {
	t.Helper()
	h, err := st.GetHome(context.Background(), id)
	if err != nil {
		t.Fatal(err)
	}
	h.Status = model.HomeReady
	limit := int64(10 << 30)
	h.HardLimitBytes = &limit
	h.Enforce = "project_quota"
	if _, err := st.UpdateHome(context.Background(), *h, uuid.Nil); err != nil {
		t.Fatal(err)
	}
}

func TestEnsureSubjectGetsSafeDefaults(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	id := uuid.New()
	sub, err := st.EnsureSubject(ctx, id, "member", "")
	if err != nil {
		t.Fatal(err)
	}
	if sub.Tier != model.TierBasic || sub.IsAdmin || sub.Status != model.AccountActive {
		t.Fatalf("unsafe defaults: %+v", sub)
	}
	acct, err := st.GetAccount(ctx, id)
	if err != nil {
		t.Fatal(err)
	}
	want := engine.DefaultBudget(model.TierBasic)
	if acct.Limits.MaxWorkspaces == nil || *acct.Limits.MaxWorkspaces != *want.MaxWorkspaces {
		t.Fatalf("default budget not applied: %+v", acct.Limits)
	}
	home, err := st.GetHome(ctx, id)
	if err != nil {
		t.Fatal(err)
	}
	if home.Status != model.HomeNotConfigured || home.Configured() {
		t.Fatalf("new home must not be ready: %+v", home)
	}
}

func TestAdmissionCreateCommitAndRelease(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	if _, err := st.EnsureSubject(ctx, id, "member", ""); err != nil {
		t.Fatal(err)
	}

	// Home not ready blocks creation.
	d := admit(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if d.Allow || d.Err.Code != model.CodeHomeNotReady {
		t.Fatalf("want HOME_NOT_READY, got %v", d.Err)
	}

	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatalf("admit: %v", d.Err)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Reserved.CPUMillicores != 1000 || acct.Usage.CPUMillicores != 0 {
		t.Fatalf("reservation not in ledger: %+v", acct)
	}
	if _, err := st.CommitReservation(ctx, res.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	acct, _ = st.GetAccount(ctx, id)
	if acct.Reserved.CPUMillicores != 0 || acct.Usage.CPUMillicores != 1000 || acct.Usage.Workspaces != 1 {
		t.Fatalf("commit did not move counters: %+v", acct)
	}

	// A second workspace reserves separately.
	res2, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatalf("second admit: %v", d.Err)
	}
	if _, err := st.ReleaseReservation(ctx, res2.ID, model.ReleaseBuildFailed, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	acct, _ = st.GetAccount(ctx, id)
	if acct.Reserved.CPUMillicores != 0 || acct.Usage.CPUMillicores != 1000 {
		t.Fatalf("release changed usage: %+v", acct)
	}
}

func TestAdmissionIsIdempotentByBuildIntent(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	intent := uuid.New()
	ws := uuid.New()
	r1, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), intent, "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	r2, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), intent, "create")
	if !d.Allow || r1.ID != r2.ID {
		t.Fatalf("replay must return the same reservation: %v %v", r1.ID, r2.ID)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Reserved.CPUMillicores != 1000 {
		t.Fatalf("replay double counted: %+v", acct)
	}
}

func TestConcurrentAdmissionCannotOversubscribe(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	// 2 vCPU total, room for two 1 vCPU workspaces.
	acct, _ := st.GetAccount(ctx, id)
	limits := acct.Limits
	*limits.CPUMillicores = 2000
	*limits.MaxWorkspaces = 10
	if _, _, err := st.UpdateSubject(ctx, id, uuid.New(), store.SubjectPatch{Budget: &limits, Reason: "test"}, time.Now()); err != nil {
		t.Fatal(err)
	}

	const n = 8
	var wg sync.WaitGroup
	var mu sync.Mutex
	allowed := 0
	for i := 0; i < n; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
			if d.Allow {
				mu.Lock()
				allowed++
				mu.Unlock()
			}
		}()
	}
	wg.Wait()
	if allowed != 2 {
		t.Fatalf("allowed %d concurrent workspaces, want exactly 2", allowed)
	}
	final, _ := st.GetAccount(ctx, id)
	if final.Reserved.CPUMillicores > 2000 {
		t.Fatalf("ledger oversubscribed: %+v", final)
	}
}

func TestApproveIssuesGrantOnceAndRejectsSelfApproval(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, gpuTpl, _ := seedPools(t, st)
	member := uuid.New()
	admin := uuid.New()
	_, _ = st.EnsureSubject(ctx, member, "member", "")
	_, _ = st.EnsureSubject(ctx, admin, "admin", "")
	readyHome(t, st, member)

	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{
		SubjectID: member, Pool: model.PoolGPUStandard,
		Spec: spec(4000, 16<<30, withGPU()), DurationSeconds: 3600, Reason: "need a gpu",
		Now: time.Now().UTC(),
	})
	if err != nil {
		t.Fatal(err)
	}
	// Self approval is refused.
	if _, _, err := st.ApproveRequest(ctx, store.ApproveInput{
		RequestID: req.ID, ActorID: member, ValidFrom: time.Now().UTC(),
		ValidUntil: time.Now().UTC().Add(time.Hour), Reason: "self", Now: time.Now().UTC(),
	}); err == nil {
		t.Fatal("self approval must fail")
	}
	now := time.Now().UTC()
	_, grant, err := st.ApproveRequest(ctx, store.ApproveInput{
		RequestID: req.ID, ActorID: admin, ValidFrom: now,
		ValidUntil: now.Add(time.Hour), Reason: "ok", Now: now,
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := st.ApproveRequest(ctx, store.ApproveInput{
		RequestID: req.ID, ActorID: admin, ValidFrom: now,
		ValidUntil: now.Add(time.Hour), Reason: "again", Now: now,
	}); err == nil {
		t.Fatal("duplicate approval must conflict")
	}

	// The grant authorises exactly the approved pool and spec.
	ws := uuid.New()
	_, d := admitFull(t, st, member, ws, gpuTpl, spec(4000, 16<<30, withGPU()), uuid.New(), "create")
	if !d.Allow {
		t.Fatalf("grant should allow: %v", d.Err)
	}
	_ = grant
}

func TestGrantExpiryAndRevocationBlockNewBuilds(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	_, gpuTpl, _ := seedPools(t, st)
	member := uuid.New()
	admin := uuid.New()
	_, _ = st.EnsureSubject(ctx, member, "member", "")
	_, _ = st.EnsureSubject(ctx, admin, "admin", "")
	readyHome(t, st, member)
	now := time.Now().UTC()

	// Approved in the past: expired by the time we try to use it.
	req, _, err := st.CreateRequest(ctx, store.CreateRequestInput{
		SubjectID: member, Pool: model.PoolGPUStandard, Spec: spec(4000, 16<<30),
		DurationSeconds: 3600, Reason: "gpu", Now: now.Add(-3 * time.Hour),
	})
	if err != nil {
		t.Fatal(err)
	}
	_, grant, err := st.ApproveRequest(ctx, store.ApproveInput{
		RequestID: req.ID, ActorID: admin, ValidFrom: now.Add(-2 * time.Hour),
		ValidUntil: now.Add(-time.Hour), Reason: "past", Now: now.Add(-2 * time.Hour),
	})
	if err != nil {
		t.Fatal(err)
	}
	_, d := admitFull(t, st, member, uuid.New(), gpuTpl, spec(4000, 16<<30, withGPU()), uuid.New(), "create")
	if d.Allow || d.Err.Code != model.CodeGrantExpired {
		t.Fatalf("want GRANT_EXPIRED, got %v", d.Err)
	}

	// Revoked grant.
	req2, _, err := st.CreateRequest(ctx, store.CreateRequestInput{
		SubjectID: member, Pool: model.PoolGPUStandard, Spec: spec(4000, 16<<30),
		DurationSeconds: 3600, Reason: "gpu2", Now: now,
	})
	if err != nil {
		t.Fatal(err)
	}
	_, g2, err := st.ApproveRequest(ctx, store.ApproveInput{
		RequestID: req2.ID, ActorID: admin, ValidFrom: now,
		ValidUntil: now.Add(time.Hour), Reason: "ok", Now: now,
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := st.RevokeGrant(ctx, g2.ID, admin, "changed my mind", now); err != nil {
		t.Fatal(err)
	}
	_, d = admitFull(t, st, member, uuid.New(), gpuTpl, spec(4000, 16<<30, withGPU()), uuid.New(), "create")
	if d.Allow || d.Err.Code != model.CodeGrantRevoked {
		t.Fatalf("want GRANT_REVOKED, got %v", d.Err)
	}
	_ = grant
}

func TestBindingNamespaceIsDerivedNotTrusted(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	// A forged namespace must be rejected.
	if _, err := st.RegisterBinding(ctx, store.RegisterBindingInput{
		WorkspaceID: ws, SubjectID: id, TemplateID: cpuTpl, TemplateVersionID: uuid.New(),
		Namespace: "lab-ws-deadbeef", Pool: model.PoolCPU, Spec: spec(1000, 1<<30),
		ReservationID: res.ID, Now: time.Now().UTC(),
	}); err == nil {
		t.Fatal("forged namespace must be rejected")
	}
	b, err := st.RegisterBinding(ctx, store.RegisterBindingInput{
		WorkspaceID: ws, SubjectID: id, TemplateID: cpuTpl, TemplateVersionID: uuid.New(),
		Namespace: model.NamespaceFor(id), Pool: model.PoolCPU, Spec: spec(1000, 1<<30),
		ReservationID: res.ID, Now: time.Now().UTC(),
	})
	if err != nil {
		t.Fatal(err)
	}
	if b.Namespace != model.NamespaceFor(id) {
		t.Fatalf("namespace = %q", b.Namespace)
	}
	// Re-registering with a different owner is a conflict.
	other := uuid.New()
	_, _ = st.EnsureSubject(ctx, other, "other", "")
	if _, err := st.RegisterBinding(ctx, store.RegisterBindingInput{
		WorkspaceID: ws, SubjectID: other, TemplateID: cpuTpl, TemplateVersionID: uuid.New(),
		Namespace: model.NamespaceFor(other), Pool: model.PoolCPU, Spec: spec(1000, 1<<30),
		ReservationID: res.ID, Now: time.Now().UTC(),
	}); err == nil {
		t.Fatal("rebinding a workspace to another owner must conflict")
	}
}

func TestExpiredReservationIsSweptAndCapacityReturned(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	_, d := admitFull(t, st, id, uuid.New(), cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if n, err := st.ExpireReservations(ctx, time.Now().UTC().Add(time.Hour), 10); err != nil || n != 1 {
		t.Fatalf("sweep = %d, %v", n, err)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Reserved.CPUMillicores != 0 {
		t.Fatalf("swept reservation still holds capacity: %+v", acct)
	}
}

func TestMigrationIsIdempotentAndDataSurvivesReopen(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	if err := st.Migrate(ctx); err != nil {
		t.Fatalf("second migrate: %v", err)
	}
	st2, err := store.Open(ctx, testdb.DSN(t))
	if err != nil {
		t.Fatal(err)
	}
	defer st2.Close()
	sub, err := st2.GetSubject(ctx, id)
	if err != nil || sub.Username != "member" {
		t.Fatalf("data did not survive reopen: %v %v", sub, err)
	}
}

// --- helpers ---

func spec(cpu int64, mem int64, opts ...func(*model.Spec)) model.Spec {
	s := model.Spec{CPUMillicores: cpu, MemoryBytes: mem}
	for _, o := range opts {
		o(&s)
	}
	return s
}

func withGPU() func(*model.Spec) {
	return func(s *model.Spec) { s.GPUStandard = 1 }
}

func admit(t *testing.T, st *store.PG, subject, ws, tpl uuid.UUID, s model.Spec, intent uuid.UUID, transition string) engine.Decision {
	t.Helper()
	_, d := admitFull(t, st, subject, ws, tpl, s, intent, transition)
	return d
}

func admitFull(t *testing.T, st *store.PG, subject, ws, tpl uuid.UUID, s model.Spec, intent uuid.UUID, transition string) (*model.Reservation, engine.Decision) {
	t.Helper()
	res, d, err := st.Admit(context.Background(), store.AdmitInput{
		SubjectID: subject, WorkspaceID: ws, TemplateID: tpl, TemplateVersionID: uuid.New(),
		Transition: transition, Spec: s, BuildIntentID: intent, Now: time.Now().UTC(),
	})
	if err != nil {
		t.Fatalf("admit error: %v", err)
	}
	return res, d
}

func TestStopReleasesCapacityAndRestartReacquires(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.CommitReservation(ctx, res.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 1000 || acct.Usage.Workspaces != 1 {
		t.Fatalf("after commit: %+v", acct.Usage)
	}

	// Evidence first: the Pod is observed gone after the commit.
	if _, err := st.RecordObservations(ctx, []store.Observation{{
		WorkspaceID: ws, CoderUserID: id, Namespace: model.NamespaceFor(id), Kind: "pod",
		Name: "ws", State: "missing", ObservedAt: time.Now().UTC().Add(time.Second),
	}}); err != nil {
		t.Fatal(err)
	}
	released, err := st.ReleaseWorkspace(ctx, ws, model.ReleaseReclaimed, "", time.Now().UTC())
	if err != nil {
		t.Fatalf("release workspace: %v", err)
	}
	if released.State != model.ReservationReleased {
		t.Fatalf("state = %s", released.State)
	}
	acct, _ = st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 0 || acct.Usage.Workspaces != 0 || acct.Usage.MemoryBytes != 0 {
		t.Fatalf("capacity not returned: %+v", acct.Usage)
	}

	// A second stop is a no-op, not an accounting error.
	if _, err := st.ReleaseWorkspace(ctx, ws, model.ReleaseReclaimed, "", time.Now().UTC()); err == nil {
		t.Fatal("second release should report no live reservation")
	}

	// Starting again re-acquires exactly one workspace slot.
	res2, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "start")
	if !d.Allow {
		t.Fatalf("restart: %v", d.Err)
	}
	if _, err := st.CommitReservation(ctx, res2.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	acct, _ = st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 1000 || acct.Usage.Workspaces != 1 {
		t.Fatalf("restart accounting wrong: %+v", acct.Usage)
	}
}

func TestRestartDoesNotDoubleCount(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(2000, 2<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.CommitReservation(ctx, res.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	// Restart with the same spec and a new build intent.
	res2, d := admitFull(t, st, id, ws, cpuTpl, spec(2000, 2<<30), uuid.New(), "start")
	if !d.Allow {
		t.Fatalf("restart: %v", d.Err)
	}
	if res2.ID != res.ID {
		t.Fatalf("restart should reuse the committed reservation, got %v want %v", res2.ID, res.ID)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 2000 || acct.Usage.Workspaces != 1 {
		t.Fatalf("restart double counted: %+v", acct.Usage)
	}
}

func TestSpecChangeReplacesTheReservation(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.CommitReservation(ctx, res.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	res2, d := admitFull(t, st, id, ws, cpuTpl, spec(4000, 4<<30), uuid.New(), "update")
	if !d.Allow {
		t.Fatalf("update: %v", d.Err)
	}
	if _, err := st.CommitReservation(ctx, res2.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 4000 || acct.Usage.Workspaces != 1 {
		t.Fatalf("update should replace, not add: %+v", acct.Usage)
	}
	// The old reservation must no longer hold capacity.
	if old, err := st.GetReservation(ctx, res.ID); err != nil || old.State != model.ReservationReleased {
		t.Fatalf("old reservation state = %v %v", old, err)
	}
}

func TestRunningObservationCommitsReservation(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Reserved.CPUMillicores != 1000 || acct.Usage.CPUMillicores != 0 {
		t.Fatalf("before observation: %+v", acct)
	}
	if _, err := st.RecordObservations(ctx, []store.Observation{{
		WorkspaceID: ws, CoderUserID: id, Namespace: model.NamespaceFor(id), Kind: "pod",
		Name: "ws", ObjectUID: "uid-1", State: "running",
		CPU: 1000, Memory: 1 << 30, ObservedAt: time.Now().UTC(),
	}}); err != nil {
		t.Fatal(err)
	}
	got, err := st.GetReservation(ctx, res.ID)
	if err != nil {
		t.Fatal(err)
	}
	if got.State != model.ReservationCommitted {
		t.Fatalf("running observation did not commit the reservation: %s", got.State)
	}
	acct, _ = st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 1000 || acct.Reserved.CPUMillicores != 0 {
		t.Fatalf("ledger not moved: %+v", acct)
	}
}

func TestSweeperSkipsRunningWorkspace(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.RecordObservations(ctx, []store.Observation{{
		WorkspaceID: ws, CoderUserID: id, Namespace: model.NamespaceFor(id), Kind: "pod",
		Name: "ws", State: "running", ObservedAt: time.Now().UTC(),
	}}); err != nil {
		t.Fatal(err)
	}
	// Even far in the future, a reservation with running evidence is not swept.
	if n, err := st.ExpireReservations(ctx, time.Now().UTC().Add(24*time.Hour), 10); err != nil || n != 0 {
		t.Fatalf("sweep = %d, %v", n, err)
	}
	got, _ := st.GetReservation(ctx, res.ID)
	if got.State == model.ReservationExpired {
		t.Fatal("running workspace reservation was expired")
	}
}

func TestReleaseWithoutEvidenceIsRefused(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	cpuTpl, _, _ := seedPools(t, st)
	id := uuid.New()
	_, _ = st.EnsureSubject(ctx, id, "member", "")
	readyHome(t, st, id)
	ws := uuid.New()
	res, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "create")
	if !d.Allow {
		t.Fatal(d.Err)
	}
	if _, err := st.CommitReservation(ctx, res.ID, uuid.New(), ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.ReleaseWorkspace(ctx, ws, model.ReleaseReclaimed, "", time.Now().UTC()); err == nil {
		t.Fatal("release without a missing-object observation must be refused")
	}
}
