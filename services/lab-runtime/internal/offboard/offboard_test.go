package offboard

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/expiry"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

const (
	testOwner     = "11111111-1111-4111-8111-111111111111"
	testStorage   = "11111111111111111111111111111111"
	testClaim     = "exchange-" + testStorage
	testWorkspace = "22222222-2222-4222-8222-222222222222"
	testBuild     = "33333333-3333-4333-8333-333333333333"
	testNamespace = "coder-u-" + testOwner
)

type fakePolicy struct {
	state  policy.DesiredState
	err    error
	calls  int
	onCall func(call int)
}

func (f *fakePolicy) DesiredState(context.Context, int64) (policy.DesiredState, error) {
	f.calls++
	if f.onCall != nil {
		f.onCall(f.calls)
	}
	if f.err != nil {
		return policy.DesiredState{}, f.err
	}
	return f.state, nil
}

type fakeKube struct {
	namespace map[string]any
	pvc       map[string]any
	pv        map[string]any
	pods      []map[string]any
	getErr    error
	listErr   error
}

func (f *fakeKube) GetObject(_ context.Context, r kube.Resource, namespace, name string) (map[string]any, bool, error) {
	if f.getErr != nil {
		return nil, false, f.getErr
	}
	switch r.Plural {
	case "namespaces":
		return f.namespace, f.namespace != nil, nil
	case "persistentvolumeclaims":
		return f.pvc, f.pvc != nil, nil
	case "persistentvolumes":
		return f.pv, f.pv != nil, nil
	}
	return nil, false, nil
}

func (f *fakeKube) ListObjects(_ context.Context, r kube.Resource, namespace, selector string) ([]map[string]any, error) {
	if f.listErr != nil {
		return nil, f.listErr
	}
	if r.Plural == "pods" {
		return f.pods, nil
	}
	return nil, nil
}

type fakeCoder struct {
	workspaces   map[string]expiry.Workspace
	stops        int
	suspends     int
	stopErr      error
	workErr      error
	stopNewBuild bool
	afterStop    func(workspaceID string)
}

func (f *fakeCoder) Workspace(_ context.Context, id string) (expiry.Workspace, error) {
	if f.workErr != nil {
		return expiry.Workspace{}, f.workErr
	}
	ws, ok := f.workspaces[id]
	if !ok {
		return expiry.Workspace{}, errors.New("workspace not found")
	}
	if ws.LatestBuild != nil {
		b := *ws.LatestBuild
		ws.LatestBuild = &b
	}
	return ws, nil
}

func (f *fakeCoder) Stop(_ context.Context, target expiry.StopTarget) (string, error) {
	if target.OwnerID != testOwner {
		return "", expiry.ErrStale
	}
	workspaceID, expectedBuildID := target.WorkspaceID, target.BuildID
	f.stops++
	if f.stopErr != nil {
		return "", f.stopErr
	}
	ws := f.workspaces[workspaceID]
	if ws.LatestBuild == nil || ws.LatestBuild.ID != expectedBuildID {
		return "", errors.New("stale build")
	}
	ws.LatestBuild.Status = "stopped"
	if f.stopNewBuild {
		ws.LatestBuild.ID = "stop-" + workspaceID
	}
	f.workspaces[workspaceID] = ws
	if f.afterStop != nil {
		f.afterStop(workspaceID)
	}
	return "stop-" + workspaceID, nil
}

func (f *fakeCoder) SuspendUser(_ context.Context, userID string) (string, error) {
	f.suspends++
	if userID != testOwner {
		return "", errors.New("wrong user")
	}
	return "suspended", nil
}

func (f *fakeCoder) UserStatus(_ context.Context, userID string) (string, error) {
	if userID != testOwner {
		return "", errors.New("wrong user")
	}
	return "suspended", nil
}

func revokedDesired(status, phase string, generation int64) policy.DesiredState {
	uid := int64(31011)
	return policy.DesiredState{APIVersion: "v1", Kind: "Want", Version: 1, Revision: 1,
		Users: []policy.User{{UserID: testOwner, Username: "member", Status: status, Tier: "basic", Namespace: testNamespace,
			Home: policy.HomeProjection{Claim: "home-" + testOwner, UID: &uid, GID: &uid},
			Exchange: &policy.ExchangeProjection{StorageID: testStorage, Claim: testClaim, PosixUID: 31011,
				CapacityBytes: policy.ExchangeCapacityBytes, Generation: generation, Phase: phase,
				PVCUID: "00000000-0000-0000-0000-000000000065", VolumeHandle: "pvc-00000000-0000-0000-0000-000000000065"}}}}
}

func revokedNamespace(generation int64, phase string) map[string]any {
	return map[string]any{"metadata": map[string]any{"name": testNamespace, "labels": map[string]any{project.ManagedByLabel: project.ManagedByValue},
		"annotations": map[string]any{project.ExchangePhaseAnno: phase, project.ExchangeStorageAnno: testStorage,
			project.ExchangeClaimAnno: testClaim, project.ExchangeGenerationAnno: fmt.Sprint(generation),
			project.ExchangePVCUIDAnno:       "00000000-0000-0000-0000-000000000065",
			project.ExchangeVolumeHandleAnno: "pvc-00000000-0000-0000-0000-000000000065"}}}
}

func workspacePod(name, uid, workspaceID, buildID, owner string) map[string]any {
	return map[string]any{"metadata": map[string]any{"name": name, "namespace": testNamespace, "uid": uid,
		"labels": map[string]any{"app": "coder-workspace", project.OwnerIDLabel: owner, project.WorkspaceIDLabel: workspaceID, "lab.example/build-id": buildID}},
		"spec": map[string]any{"volumes": []any{map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": testClaim}}}}}
}

func newFixture() (*Executor, *fakeKube, *fakeCoder, *fakePolicy, *MemoryStore) {
	now := time.Date(2026, 12, 20, 0, 0, 0, 0, time.UTC)
	kube := &fakeKube{namespace: revokedNamespace(2, "revoked"), pods: []map[string]any{workspacePod("work", "pod-1", testWorkspace, testBuild, testOwner)},
		pvc: map[string]any{"metadata": map[string]any{"name": testClaim, "namespace": testNamespace, "uid": "00000000-0000-0000-0000-000000000065",
			"labels": map[string]any{project.OwnerIDLabel: testOwner},
			"annotations": map[string]any{project.ExchangeEnabledAnno: "true", project.StorageIDLabel: testStorage,
				project.ExchangeStorageAnno: testStorage, project.BootstrapGenerationLabel: "1"}},
			"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "volumeMode": "Filesystem",
				"accessModes": []any{"ReadWriteMany"}, "volumeName": "pvc-00000000-0000-0000-0000-000000000065",
				"resources": map[string]any{"requests": map[string]any{"storage": "10Gi"}}},
			"status": map[string]any{"phase": "Bound"}},
		pv: map[string]any{"metadata": map[string]any{"name": "pvc-00000000-0000-0000-0000-000000000065"},
			"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "persistentVolumeReclaimPolicy": "Retain",
				"accessModes": []any{"ReadWriteMany"}, "capacity": map[string]any{"storage": "10Gi"},
				"claimRef": map[string]any{"namespace": testNamespace, "name": testClaim, "uid": "00000000-0000-0000-0000-000000000065"},
				"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": "pvc-00000000-0000-0000-0000-000000000065"}}}}
	coder := &fakeCoder{workspaces: map[string]expiry.Workspace{testWorkspace: {ID: testWorkspace, OwnerID: testOwner,
		LatestBuild: &expiry.Build{ID: testBuild, WorkspaceID: testWorkspace, Status: "running"}}}}
	pol := &fakePolicy{state: revokedDesired("active", "revoked", 2)}
	store := &MemoryStore{}
	e := &Executor{Policy: pol, Kube: kube, Coder: coder, Store: store, Enabled: true,
		OwnerID: testOwner, StorageID: testStorage, Now: func() time.Time { return now }}
	return e, kube, coder, pol, store
}

// A restarted process shares external state but never the executor's mutex.
func restartedFixture(e *Executor) *Executor {
	return &Executor{
		Policy: e.Policy, Kube: e.Kube, Coder: e.Coder, Store: e.Store, Enabled: e.Enabled,
		OwnerID: e.OwnerID, StorageID: e.StorageID, Namespace: e.Namespace,
		Identity: e.Identity, LeaseDuration: e.LeaseDuration, Now: e.Now,
		BaseBackoff: e.BaseBackoff, MaxBackoff: e.MaxBackoff, Logger: e.Logger,
	}
}

func TestOffboardStopsAndVerifiesOneRevokedWorkspace(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	var stopped bool
	coder.afterStop = func(string) { stopped = true; kube.pods = nil }
	statuses, err := e.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 || coder.suspends != 0 {
		t.Fatalf("stops=%d suspends=%d", coder.stops, coder.suspends)
	}
	if !stopped {
		t.Fatal("stop was not submitted")
	}
	if len(statuses) != 1 || len(statuses[0].Workspaces) != 1 || statuses[0].Workspaces[0].State != StateStopped {
		t.Fatalf("status=%+v", statuses)
	}
	if statuses[0].Account.State != "not-disabled" {
		t.Fatalf("exchange-only revocation changed account status: %+v", statuses[0].Account)
	}
}

func TestOffboardLeavesOldPodBlockedAndRetriesBoundedly(t *testing.T) {
	e, _, coder, _, store := newFixture()
	statuses, err := e.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stops=%d", coder.stops)
	}
	ws := statuses[0].Workspaces[0]
	if ws.State != StateStopping || ws.LastError == "" {
		t.Fatalf("old pod not reported: %+v", ws)
	}
	// Repeated replay inside the backoff window does not call Stop again.
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("replay stopped again: %d", coder.stops)
	}
	state, _ := store.Load(context.Background())
	if state.Workspaces[workspaceKey(testWorkspace, testBuild)].NextAttempt.IsZero() {
		t.Fatal("no bounded retry timestamp")
	}
}

func TestOffboardTreatsCoderSuspendedAccountAsFullDisableOnly(t *testing.T) {
	e, _, coder, pol, _ := newFixture()
	pol.state = revokedDesired("active", "revoked", 2)
	pol.state.Users[0].Exchange.FullAccountDisabled = true
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.suspends != 1 || coder.stops != 1 {
		t.Fatalf("suspends=%d stops=%d", coder.suspends, coder.stops)
	}
	// Full account suspension remains idempotent on replay.
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.suspends != 1 {
		t.Fatalf("suspended again: %d", coder.suspends)
	}
	e2, _, coder2, pol2, _ := newFixture()
	pol2.state = revokedDesired("active", "revoked", 2)
	if _, err := e2.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder2.suspends != 0 {
		t.Fatal("exchange-only revocation suspended the account")
	}
	e3, _, coder3, pol3, _ := newFixture()
	pol3.state = revokedDesired("suspended", "revoked", 2) // global state only; no explicit full-account fact
	if _, err := e3.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder3.suspends != 0 {
		t.Fatal("global suspended status invented full_account_disabled")
	}
}

func TestOffboardReportsDAVBootAndOtherOwnerWithoutStopping(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	other := "44444444-4444-4444-8444-444444444444"
	otherBuild := "55555555-5555-4555-8555-555555555555"
	kube.pods = []map[string]any{
		workspacePod("work", "pod-1", testWorkspace, testBuild, testOwner),
		workspacePod("other", "pod-2", other, otherBuild, other),
		{"metadata": map[string]any{"name": "dav", "namespace": testNamespace, "uid": "pod-dav", "labels": map[string]any{project.DAVAppLabel: project.DAVAppValue}},
			"spec": map[string]any{"volumes": []any{map[string]any{"name": "exchange", "persistentVolumeClaim": map[string]any{"claimName": testClaim}}}}},
		{"metadata": map[string]any{"name": "boot", "namespace": testNamespace, "uid": "pod-boot", "labels": map[string]any{project.DAVAppLabel: project.ExchangeBootstrapAppValue}},
			"spec": map[string]any{"volumes": []any{map[string]any{"name": "bootstrap", "persistentVolumeClaim": map[string]any{"claimName": testClaim}}}}},
		{"metadata": map[string]any{"name": "ordinary", "namespace": testNamespace, "uid": "pod-ordinary", "labels": map[string]any{"app": "coder-workspace"}},
			"spec": map[string]any{"volumes": []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-" + testOwner}}}}},
	}
	coder.afterStop = func(string) { kube.pods = nil }
	statuses, err := e.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stopped %d workspaces; want only the configured owner's workspace", coder.stops)
	}
	if len(statuses[0].DAVLeftovers) != 1 || len(statuses[0].BootstrapLeftovers) != 1 || len(statuses[0].UnknownLeftovers) != 1 {
		t.Fatalf("leftovers=%+v", statuses[0])
	}
}

func TestOffboardUsesAdmissionGenerationAndIgnoresOldGeneration(t *testing.T) {
	e, kube, coder, pol, store := newFixture()
	// Namespace still says ready: admission would allow mounts, so no Coder calls.
	kube.namespace = revokedNamespace(2, "ready")
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 || coder.suspends != 0 {
		t.Fatalf("stopped before admission effective: %d", coder.stops)
	}
	state, _ := store.Load(context.Background())
	if state.Phase != "revoked" {
		t.Fatalf("state phase=%q", state.Phase)
	}
	// A ready reauthorization with a new generation supersedes old stop state.
	kube.namespace = revokedNamespace(3, "ready")
	pol.state = revokedDesired("active", "ready", 3)
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatal("old generation stopped a reauthorized workspace")
	}
}

func TestOffboardObservationFailureDoesNotStop(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	kube.listErr = errors.New("apiserver unavailable")
	if _, err := e.Reconcile(context.Background()); err == nil {
		t.Fatal("list failure was hidden")
	}
	if coder.stops != 0 {
		t.Fatalf("list failure still stopped %d", coder.stops)
	}
}

func TestOffboardWrongOwnerLatestBuildAndVolumeAreRejected(t *testing.T) {
	e, _, coder, _, store := newFixture()
	coder.workspaces[testWorkspace] = expiry.Workspace{ID: testWorkspace, OwnerID: "99999999-9999-4999-8999-999999999999",
		LatestBuild: &expiry.Build{ID: testBuild, Status: "running"}}
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatal("wrong owner was stopped")
	}
	// Latest build mismatch is also a block, not a stop of a stale Pod.
	e2, _, coder2, _, _ := newFixture()
	coder2.workspaces[testWorkspace].LatestBuild.ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
	if _, err := e2.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder2.stops != 0 {
		t.Fatal("stale build was stopped")
	}
	_ = store
}

func TestOffboardRestartResumeAndConcurrentReplay(t *testing.T) {
	e, kube, coder, _, store := newFixture()
	// First run leaves the old Pod mounted but Coder reports stopped.
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stops=%d", coder.stops)
	}
	// A new process with the same persisted state resumes and observes.
	e2 := restartedFixture(e)
	e2.Store = store
	e2.Now = func() time.Time { return time.Date(2026, 12, 20, 0, 5, 0, 0, time.UTC) }
	if _, err := e2.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("restart invented a second stop: %d", coder.stops)
	}
	// After the old Pod disappears, the persisted stopping state completes.
	kube.pods = nil
	if _, err := e2.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	state, _ := store.Load(context.Background())
	if state.Workspaces[workspaceKey(testWorkspace, testBuild)].State != StateStopped {
		t.Fatalf("restart did not finish: %+v", state.Workspaces)
	}
}

func TestOffboardLeasePreventsSecondHolder(t *testing.T) {
	e, _, coder, _, store := newFixture()
	e.Identity, e.LeaseDuration = "holder-a", time.Hour
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	before := coder.stops
	e2 := restartedFixture(e)
	e2.Identity = "holder-b"
	statuses, err := e2.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if statuses[0].State != "lease-held" || coder.stops != before {
		t.Fatalf("lease did not block: %+v stops=%d", statuses[0], coder.stops)
	}
	_ = store
}

func TestOffboardNoPodsAndNoRevocationDoNothing(t *testing.T) {
	e, kube, coder, pol, _ := newFixture()
	kube.pods = nil
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatal("no pods but stopped")
	}
	pol.state = revokedDesired("active", "ready", 2)
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatal("non-revoked binding stopped")
	}
}

func TestOffboardMultipleWorkspacesAndMounts(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	ws2 := "66666666-6666-4666-8666-666666666666"
	build2 := "77777777-7777-4777-8777-777777777777"
	kube.pods = []map[string]any{
		workspacePod("work", "pod-1", testWorkspace, testBuild, testOwner),
		workspacePod("work-dup", "pod-1b", testWorkspace, testBuild, testOwner),
		workspacePod("other-ws", "pod-2", ws2, build2, testOwner),
	}
	coder.workspaces[ws2] = expiry.Workspace{ID: ws2, OwnerID: testOwner, LatestBuild: &expiry.Build{ID: build2, Status: "running"}}
	coder.afterStop = func(workspaceID string) {
		kept := kube.pods[:0]
		for _, pod := range kube.pods {
			labels := stringMap(nestedMap(pod, "metadata")["labels"])
			if labels[project.WorkspaceIDLabel] != workspaceID {
				kept = append(kept, pod)
			}
		}
		kube.pods = kept
	}
	statuses, err := e.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if coder.stops != 2 {
		t.Fatalf("stops=%d want 2", coder.stops)
	}
	if len(statuses[0].Workspaces) != 2 {
		t.Fatalf("workspace states=%+v", statuses[0].Workspaces)
	}
	for _, ws := range statuses[0].Workspaces {
		if ws.State != StateStopped {
			t.Fatalf("workspace not stopped: %+v", ws)
		}
	}
}

func TestOffboardMountRebuildIsStoppedAgain(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	coder.afterStop = func(string) { kube.pods = nil }
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stops=%d", coder.stops)
	}
	// A newly created Pod for the same still-running build must be stopped again.
	kube.pods = []map[string]any{workspacePod("work-rebuilt", "pod-2", testWorkspace, testBuild, testOwner)}
	coder.workspaces[testWorkspace].LatestBuild.Status = "running"
	coder.afterStop = func(string) { kube.pods = nil }
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 2 {
		t.Fatalf("rebuild was not stopped: %d", coder.stops)
	}
}

func TestOffboardDefaultLeaseKeepsConfigurationImmutable(t *testing.T) {
	e, _, _, _, _ := newFixture()
	e.Identity = "primary"
	if err := e.Validate(); err != nil {
		t.Fatal(err)
	}
	var state State
	e.applyLease(&state, e.now())
	if e.LeaseDuration != 0 || state.LeaseHolder != e.Identity || state.LeaseUntil.Sub(e.now()) != 2*time.Minute {
		t.Fatal("unexpected default lease")
	}
}

func TestOffboardConcurrentReplayStopsOnce(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	coder.afterStop = func(string) { kube.pods = nil }
	done := make(chan error, 2)
	for i := 0; i < 2; i++ {
		go func() { _, err := e.Reconcile(context.Background()); done <- err }()
	}
	for i := 0; i < 2; i++ {
		if err := <-done; err != nil {
			t.Fatal(err)
		}
	}
	if coder.stops != 1 {
		t.Fatalf("concurrent replay stopped %d times", coder.stops)
	}
}

func TestOffboardFailureBackoffIsBoundedAndVisible(t *testing.T) {
	e, _, coder, _, store := newFixture()
	coder.stopErr = errors.New("coder unavailable")
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	state, _ := store.Load(context.Background())
	ws := state.Workspaces[workspaceKey(testWorkspace, testBuild)]
	if ws.State != StateFailed || ws.Attempt != 1 || ws.LastError == "" || ws.NextAttempt.IsZero() {
		t.Fatalf("failure not visible: %+v", ws)
	}
	// Same-time replay stays within the backoff window.
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("backoff window retried: stops=%d", coder.stops)
	}
	coder.stopErr = nil
	coder.afterStop = func(string) {}
	e.Now = func() time.Time { return time.Date(2026, 12, 20, 0, 0, 10, 0, time.UTC) }
	if _, err := e.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 2 {
		t.Fatalf("retry after backoff did not run: %d", coder.stops)
	}
	if e.backoff(20, time.Unix(0, 0)).Sub(time.Unix(0, 0)) > e.maxBackoff() {
		t.Fatal("backoff exceeded cap")
	}
}

func mustReadFixture(t *testing.T, path string) []byte {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestOffboardValidateRequiresSingleTrustedBindingAndClients(t *testing.T) {
	e, _, _, _, _ := newFixture()
	if err := e.Validate(); err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*Executor){
		"bad-owner":       func(x *Executor) { x.OwnerID = "not-a-uuid" },
		"bad-storage":     func(x *Executor) { x.StorageID = "abc" },
		"wrong-namespace": func(x *Executor) { x.Namespace = "other" },
		"missing-store":   func(x *Executor) { x.Store = nil },
	} {
		t.Run(name, func(t *testing.T) {
			c, _, _, _, _ := newFixture()
			mutate(c)
			if err := c.Validate(); err == nil {
				t.Fatal("invalid offboard config accepted")
			}
		})
	}
}

func TestOffboardAcceptsCoderStopTransitionBuildID(t *testing.T) {
	e, kube, coder, _, _ := newFixture()
	coder.stopNewBuild = true
	coder.afterStop = func(string) { kube.pods = nil }
	statuses, err := e.Reconcile(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stops=%d", coder.stops)
	}
	if len(statuses[0].Workspaces) != 1 || statuses[0].Workspaces[0].State != StateStopped {
		t.Fatalf("stop build transition not completed: %+v", statuses[0].Workspaces)
	}
}

func TestOffboardRejectsPolicyNamespaceAndRealVolumeConflicts(t *testing.T) {
	cases := map[string]func(*Executor, *fakeKube, *fakePolicy){
		"namespace-pvc-uid": func(_ *Executor, k *fakeKube, _ *fakePolicy) {
			k.namespace["metadata"].(map[string]any)["annotations"].(map[string]any)[project.ExchangePVCUIDAnno] = "00000000-0000-0000-0000-000000000099"
		},
		"namespace-handle": func(_ *Executor, k *fakeKube, _ *fakePolicy) {
			k.namespace["metadata"].(map[string]any)["annotations"].(map[string]any)[project.ExchangeVolumeHandleAnno] = "pvc-00000000-0000-0000-0000-000000000099"
		},
		"real-pvc-uid": func(_ *Executor, k *fakeKube, _ *fakePolicy) {
			k.pvc["metadata"].(map[string]any)["uid"] = "00000000-0000-0000-0000-000000000099"
		},
		"real-pv-handle": func(_ *Executor, k *fakeKube, _ *fakePolicy) {
			k.pv["spec"].(map[string]any)["csi"].(map[string]any)["volumeHandle"] = "pvc-00000000-0000-0000-0000-000000000099"
		},
		"missing-policy-evidence": func(_ *Executor, _ *fakeKube, p *fakePolicy) {
			p.state.Users[0].Exchange.PVCUID = ""
		},
		"missing-pvc": func(_ *Executor, k *fakeKube, _ *fakePolicy) { k.pvc = nil },
		"missing-pv":  func(_ *Executor, k *fakeKube, _ *fakePolicy) { k.pv = nil },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			e, k, c, p, _ := newFixture()
			mutate(e, k, p)
			_, err := e.Reconcile(context.Background())
			if err == nil {
				t.Fatal("conflicting evidence was accepted")
			}
			if c.stops != 0 || c.suspends != 0 {
				t.Fatalf("uncertain target acted: stops=%d suspends=%d", c.stops, c.suspends)
			}
		})
	}
}

func TestOffboardPreWriteGenerationChangeAndLostLeaseBlockWrites(t *testing.T) {
	for _, tc := range []struct {
		name  string
		lease bool
	}{{"generation", false}, {"lease", true}} {
		t.Run(tc.name, func(t *testing.T) {
			e, _, coder, pol, _ := newFixture()
			if tc.lease {
				e.Identity, e.LeaseDuration = "holder", time.Second
				calls := 0
				e.Now = func() time.Time {
					calls++
					return time.Date(2026, 12, 20, 0, 0, 0, 0, time.UTC).Add(time.Duration(calls) * time.Minute)
				}
			} else {
				pol.onCall = func(call int) {
					if call >= 2 {
						pol.state.Users[0].Exchange.Phase = "ready"
						pol.state.Users[0].Exchange.Generation = 3
					}
				}
			}
			_, err := e.Reconcile(context.Background())
			if err != nil {
				t.Fatal(err)
			}
			if coder.stops != 0 || coder.suspends != 0 {
				t.Fatalf("pre-write race acted: stops=%d suspends=%d", coder.stops, coder.suspends)
			}
		})
	}
}

func TestOffboardRealW2ProjectionJSON(t *testing.T) {
	raw := mustReadFixture(t, "testdata/r50_exchange_projection.json")
	var sample struct {
		Users []struct {
			Exchange *policy.ExchangeProjection `json:"exchange"`
		} `json:"users"`
	}
	if err := json.Unmarshal(raw, &sample); err != nil {
		t.Fatal(err)
	}
	if len(sample.Users) != 2 || sample.Users[1].Exchange.FullAccountDisabled {
		t.Fatalf("projection decode=%+v", sample)
	}
	if err := json.Unmarshal([]byte(`{"users":[{"exchange":{"full_account_disabled":true}}]}`), &sample); err != nil {
		t.Fatal(err)
	}
	if !sample.Users[0].Exchange.FullAccountDisabled {
		t.Fatal("full_account_disabled not decoded")
	}
}

func TestOffboardSeparatesVolumeCreationFromRevocationGeneration(t *testing.T) {
	for _, tc := range []struct {
		name                  string
		current, creation     int64
		wantStop, wantSuspend bool
		fail                  bool
	}{
		{"created-1-revoked-2", 2, 1, true, false, false},
		{"created-1-revoked-4", 4, 1, true, false, false},
		{"created-2-revoked-3", 3, 2, true, false, false},
		{"future-creation", 2, 3, false, false, true},
		{"equal-creation", 2, 2, false, false, true},
		{"zero-creation", 2, 0, false, false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			e, k, c, pol, _ := newFixture()
			pol.state.Users[0].Exchange.Generation = tc.current
			k.namespace["metadata"].(map[string]any)["annotations"].(map[string]any)[project.ExchangeGenerationAnno] = fmt.Sprint(tc.current)
			k.pvc["metadata"].(map[string]any)["annotations"].(map[string]any)[project.BootstrapGenerationLabel] = fmt.Sprint(tc.creation)
			if tc.creation == 0 {
				delete(k.pvc["metadata"].(map[string]any)["annotations"].(map[string]any), project.BootstrapGenerationLabel)
			}
			c.afterStop = func(string) { k.pods = nil }
			_, err := e.Reconcile(context.Background())
			if tc.fail {
				if err == nil {
					t.Fatal("invalid creation generation accepted")
				}
				if c.stops != 0 || c.suspends != 0 {
					t.Fatal("invalid creation generation wrote")
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if c.stops != 1 || c.suspends != 0 {
				t.Fatalf("stops=%d suspends=%d", c.stops, c.suspends)
			}
		})
	}
}

func TestOffboardFullAccountDisableStopsAndSuspendsOnceAcrossReplay(t *testing.T) {
	e, k, c, pol, _ := newFixture()
	pol.state.Users[0].Exchange.FullAccountDisabled = true
	c.afterStop = func(string) { k.pods = nil }
	for i := 0; i < 2; i++ {
		if _, err := e.Reconcile(context.Background()); err != nil {
			t.Fatal(err)
		}
	}
	if c.stops != 1 || c.suspends != 1 {
		t.Fatalf("replay stops=%d suspends=%d", c.stops, c.suspends)
	}
}
