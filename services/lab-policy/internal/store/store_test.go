package store_test

import (
	"context"
	"strings"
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
	return testdb.Open(t)
}

// Exercise bulk reads with all other connections occupied. The reader
// uses the same isolated schema, without rerunning migrations.
func singleConnection(t *testing.T, st *store.PG) *store.PG {
	t.Helper()
	dsn := st.Pool().Config().ConnString()
	sep := " "
	if strings.HasPrefix(dsn, "postgres://") || strings.HasPrefix(dsn, "postgresql://") {
		sep = "&"
	} // testdb adds search_path
	reader, err := store.OpenReadOnly(t.Context(), dsn+sep+"pool_max_conns=1")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(reader.Close)
	return reader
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
	if _, err := st.Pool().Exec(ctx, `INSERT INTO gpu_types (type_id,vendor,product_name,memory_bytes,nominal_memory_bytes,visible_memory_bytes,tier,whole_card,
		schedulable,capacity_known,node_selectors_verified,total,available,node_selector,observed_at)
		VALUES ('test-t4-16gb','NVIDIA','Test T4',16106127360,17179869184,16106127360,'standard',true,true,true,true,100,100,'{"lab.example/gpu-model":"Tesla-T4"}'::jsonb, now())
		ON CONFLICT (type_id) DO UPDATE SET total=100, available=100, capacity_known=true, schedulable=true, observed_at=now(), node_selectors_verified=true, whole_card=true, mixed_card_node=false, tier='standard'`); err != nil {
		t.Fatal(err)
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
	// r31j-home: complete trusted NFS-compatible Home facts for Decision tests.
	if _, err := st.Pool().Exec(context.Background(), `UPDATE homes SET uid=10001,gid=10001,
		project_id=100001,volume_name=$2,claim=$3,backend_kind='nfs' WHERE coder_user_id=$1`,
		id, "lab-home-"+strings.ReplaceAll(id.String(), "-", ""), model.HomeClaim(id)); err != nil {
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
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, ws, time.Now().UTC()); err != nil {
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
	input := store.AdmitInput{SubjectID: id, WorkspaceID: uuid.New(), TemplateID: cpuTpl, TemplateVersionID: uuid.New(),
		Transition: "create", Spec: spec(1000, 1<<30), BuildIntentID: intent, BuildID: uuid.New(), Now: time.Now().UTC()}
	r1, d, err := st.ReserveForTest(ctx, input)
	if err != nil {
		t.Fatal(err)
	}
	if !d.Allow {
		t.Fatal(d.Err)
	}
	r2, d, err := st.ReserveForTest(ctx, input)
	if err != nil {
		t.Fatal(err)
	}
	changed := input
	changed.BuildID = uuid.New()
	if _, _, err := st.ReserveForTest(ctx, changed); err == nil {
		t.Fatal("unrelated build reused an intent")
	}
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
		SubjectID: member, Pool: model.PoolGPUStandard, Spec: spec(4000, 16<<30, withGPU()),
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
		SubjectID: member, Pool: model.PoolGPUStandard, Spec: spec(4000, 16<<30, withGPU()),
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

	b := model.WorkspaceBinding{
		WorkspaceID: ws, CoderUserID: id, TemplateID: cpuTpl, TemplateVersionID: uuid.New(),
		Namespace: model.NamespaceFor(id), Pool: res.Pool, Spec: res.Spec, ReservationID: res.ID,
		BuildID: res.BuildID, SpecRevision: res.SpecRevision, RegisteredAt: time.Now().UTC(),
	}
	bad := b
	bad.Namespace = "lab-ws-deadbeef"
	if _, err := st.RegisterBindingRevision(ctx, bad); err == nil {
		t.Fatal("unexpected namespace accepted")
	}
	actual, err := st.RegisterBindingRevision(ctx, b)
	if err != nil || actual.Namespace != model.NamespaceFor(id) {
		t.Fatalf("binding=%+v err=%v", actual, err)
	}
	for _, mutate := range []func(*model.WorkspaceBinding){
		func(row *model.WorkspaceBinding) {
			row.CoderUserID = uuid.New()
			row.Namespace = model.NamespaceFor(row.CoderUserID)
		},
		func(row *model.WorkspaceBinding) { row.WorkspaceID = uuid.New() },
		func(row *model.WorkspaceBinding) { other := uuid.New(); row.BuildID = &other },
		func(row *model.WorkspaceBinding) { row.Spec.CPUMillicores-- },
		func(row *model.WorkspaceBinding) { row.SpecRevision++ },
		func(row *model.WorkspaceBinding) { row.Pool = model.PoolGPUStandard },
	} {
		changed := b
		mutate(&changed)
		if _, err := st.RegisterBindingRevision(ctx, changed); err == nil {
			t.Fatalf("mismatched binding accepted: %+v", changed)
		}
	}
	if _, err := st.ReleaseReservation(ctx, res.ID, model.ReleaseClientCancelled, time.Now()); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RegisterBindingRevision(ctx, b); err == nil {
		t.Fatal("released reservation accepted")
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
	st2, err := store.Open(ctx, testdb.DSN(st))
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
	return func(s *model.Spec) { s.GPUStandard = 1; s.GPUTypeID = "test-t4-16gb" }
}

func admit(t *testing.T, st *store.PG, subject, ws, tpl uuid.UUID, s model.Spec, intent uuid.UUID, transition string) engine.Decision {
	t.Helper()
	_, d := admitFull(t, st, subject, ws, tpl, s, intent, transition)
	return d
}

func admitFull(t *testing.T, st *store.PG, subject, ws, tpl uuid.UUID, s model.Spec, intent uuid.UUID, transition string) (*model.Reservation, engine.Decision) {
	t.Helper()
	res, d, err := st.ReserveForTest(context.Background(), store.AdmitInput{
		SubjectID: subject, WorkspaceID: ws, TemplateID: tpl, TemplateVersionID: uuid.New(),
		Transition: transition, Spec: s, BuildIntentID: intent, BuildID: uuid.New(), Now: time.Now().UTC(),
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
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	acct, _ := st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 1000 || acct.Usage.Workspaces != 1 {
		t.Fatalf("after commit: %+v", acct.Usage)
	}

	// Evidence first: the Pod is observed gone after the commit.
	releaseWithEvidence(t, st, res, "uid-1")
	acct, _ = st.GetAccount(ctx, id)
	if acct.Usage.CPUMillicores != 0 || acct.Usage.Workspaces != 0 || acct.Usage.MemoryBytes != 0 {
		t.Fatalf("capacity not returned: %+v", acct.Usage)
	}
	// Retrying the same instance is a confirmed no-op.
	if ok, _, err := st.ReleaseInstance(ctx, releaseReq(res, "uid-1", uuid.New()), time.Now().UTC()); err != nil || !ok {
		t.Fatalf("idempotent release: %v %v", ok, err)
	}

	// Starting again re-acquires exactly one workspace slot.
	res2, d := admitFull(t, st, id, ws, cpuTpl, spec(1000, 1<<30), uuid.New(), "start")
	if !d.Allow {
		t.Fatalf("restart: %v", d.Err)
	}
	if _, err := st.CommitReservation(ctx, res2.ID, *res2.BuildID, ws, time.Now().UTC()); err != nil {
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
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	// A concurrent new build is rejected until the current one is stopped.
	if _, denied := admitFull(t, st, id, ws, cpuTpl, spec(2000, 2<<30), uuid.New(), "start"); denied.Allow || denied.Err == nil || denied.Err.Code != model.CodeConflict {
		t.Fatalf("new build reused a still-running instance: %+v", denied)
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
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	releaseWithEvidence(t, st, res, "old-instance")
	res2, d := admitFull(t, st, id, ws, cpuTpl, spec(4000, 4<<30), uuid.New(), "update")
	if !d.Allow {
		t.Fatalf("update: %v", d.Err)
	}
	if _, err := st.CommitReservation(ctx, res2.ID, *res2.BuildID, ws, time.Now().UTC()); err != nil {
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
	if _, err := st.CommitReservation(ctx, res.ID, *res.BuildID, ws, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	req := releaseReq(res, "uid-1", uuid.New())
	if _, _, err := st.ReleaseInstance(ctx, req, time.Now().UTC()); err == nil {
		t.Fatal("release without a matching missing observation must be refused")
	}
}

// releaseWithEvidence records a completed missing scan and releases the exact
// instance, asserting both the observation acceptance and the release.
func releaseWithEvidence(t *testing.T, st *store.PG, res *model.Reservation, uid string) {
	t.Helper()
	ctx := context.Background()
	if _, err := st.RegisterBindingRevision(ctx, model.WorkspaceBinding{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID, TemplateID: uuid.New(),
		TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(res.SubjectID),
		Pool: res.Pool, Spec: res.Spec, ReservationID: res.ID, BuildID: res.BuildID,
		SpecRevision: res.SpecRevision, RegisteredAt: time.Now().UTC(),
	}); err != nil {
		t.Fatal(err)
	}
	scan := uuid.New()
	_, rejected, _, err := st.RecordObservations(ctx, []store.Observation{{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID,
		Namespace: model.NamespaceFor(res.SubjectID), BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, Kind: "pod", Name: "ws",
		ObjectUID: uid, State: "missing", Source: "kubernetes",
		ObservedAt: time.Now().UTC(), ScanID: scan, ListComplete: true,
	}})
	if err != nil {
		t.Fatal(err)
	}
	if len(rejected) != 0 {
		t.Fatalf("missing observation rejected: %+v", rejected)
	}
	ok, _, err := st.ReleaseInstance(ctx, releaseReq(res, uid, scan), time.Now().UTC())
	if err != nil || !ok {
		t.Fatalf("release: %v %v", ok, err)
	}
}

func releaseReq(res *model.Reservation, uid string, scan uuid.UUID) store.ReleasedRequest {
	return store.ReleasedRequest{
		WorkspaceID: res.WorkspaceID, CoderUserID: res.SubjectID,
		Namespace: model.NamespaceFor(res.SubjectID), BuildID: *res.BuildID,
		ReservationID: res.ID, SpecRevision: res.SpecRevision, ObjectUID: uid,
		Reason: model.ReleaseStopped, ObservedAt: time.Now().UTC(), ScanID: scan,
	}
}
