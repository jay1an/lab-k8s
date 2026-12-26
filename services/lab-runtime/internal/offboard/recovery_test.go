package offboard

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/expiry"
)

type failSuspension struct{ *fakeCoder }

func (f failSuspension) SuspendUser(context.Context, string) (string, error) {
	f.suspends++
	return "", errors.New("account unavailable")
}

func TestAccountFailureCannotReportSuccess(t *testing.T) {
	for _, tc := range []struct {
		label     string
		idle      bool
		recovered string
	}{
		{"empty", true, "observed"}, {"stopped", false, "complete"},
	} {
		t.Run(tc.label, func(t *testing.T) {
			e, k, c, p, _ := newFixture()
			if tc.idle {
				k.pods = nil
			}
			c.afterStop = func(string) { k.pods = nil }
			e.Coder = failSuspension{c}
			p.state.Users[0].Exchange.FullAccountDisabled = true
			for i := 0; i < 2; i++ {
				status, err := e.Reconcile(t.Context())
				if err != nil || status[0].State != "blocked" || status[0].LastError != "account unavailable" || c.suspends != 1 {
					t.Fatalf("retry %d: status=%+v suspends=%d err=%v", i, status, c.suspends, err)
				}
			}
			// Revocation now applies to storage only. Never leave a previous
			// suspension retry queued or claim it has succeeded.
			p.state.Users[0].Exchange.FullAccountDisabled = false
			status, err := e.Reconcile(t.Context())
			a := status[0].Account
			if err != nil || status[0].State != tc.recovered || status[0].LastError != "" || a.State != "not-disabled" || a.Attempt != 0 || !a.NextAttempt.IsZero() || c.suspends != 1 {
				t.Fatalf("withdrawn: %+v err=%v", status, err)
			}
			e.Coder = c
			p.state.Users[0].Exchange.FullAccountDisabled = true
			status, err = e.Reconcile(t.Context())
			if err != nil || status[0].State != tc.recovered || status[0].Account.State != "suspended" || c.suspends != 2 {
				t.Fatalf("reasserted: %+v err=%v", status, err)
			}
		})
	}
}

func TestNoWriteAfterLosingAuthorityDuringRecheck(t *testing.T) {
	for _, tc := range []struct {
		name            string
		cancel, suspend bool
	}{
		{"lease-stop", false, false}, {"lease-account", false, true},
		{"cancel-stop", true, false}, {"cancel-account", true, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			e, _, c, p, _ := newFixture()
			e.Identity, e.LeaseDuration = "controller", time.Minute
			p.state.Users[0].Exchange.FullAccountDisabled = tc.suspend
			now := e.now()
			e.Now = func() time.Time { return now }
			ctx, cancel := context.WithCancel(t.Context())
			defer cancel()
			p.onCall = func(n int) {
				if n == 2 {
					if tc.cancel {
						cancel()
					} else {
						now = now.Add(e.LeaseDuration)
					}
				}
			}
			status, err := e.Reconcile(ctx)
			if err != nil || status[0].State != "blocked" || c.stops != 0 || c.suspends != 0 {
				t.Fatalf("status=%+v err=%v stops=%d suspends=%d", status, err, c.stops, c.suspends)
			}
		})
	}
}

type interruptedStore struct {
	*MemoryStore
	failure error
	writes  int
}

func (s *interruptedStore) Save(ctx context.Context, state State) error {
	s.writes++
	if s.writes == 1 {
		return s.failure
	}
	return s.MemoryStore.Save(ctx, state)
}

func TestCheckpointFailurePausesFurtherStops(t *testing.T) {
	e, k, c, _, store := newFixture()
	const second = "66666666-6666-4666-8666-666666666666"
	const build = "77777777-7777-4777-8777-777777777777"
	k.pods = append(k.pods, workspacePod("second", "pod-2", second, build, testOwner))
	c.workspaces[second] = expiry.Workspace{ID: second, OwnerID: testOwner, LatestBuild: &expiry.Build{ID: build, Status: "running"}}
	failed := errors.New("checkpoint unavailable")
	e.Store = &interruptedStore{MemoryStore: store, failure: failed}
	c.afterStop = func(id string) {
		if id == testWorkspace {
			// Delay Coder's readback, as if we had crashed immediately after Stop.
			c.workspaces[testWorkspace].LatestBuild.Status = "running"
		} else {
			k.pods = k.pods[:1]
		}
	}
	status, err := e.Reconcile(t.Context())
	if !errors.Is(err, failed) || status[0].State != "blocked" || c.stops != 1 ||
		!strings.Contains(status[0].LastError, failed.Error()) {
		t.Fatalf("status=%+v err=%v stops=%d", status, err, c.stops)
	}
	saved, _ := store.Load(t.Context())
	if saved.Workspaces[workspaceKey(testWorkspace, testBuild)].StopBuildID == "" {
		t.Fatal("final write did not preserve the accepted stop")
	}
	e = restartedFixture(e)
	status, err = e.Reconcile(t.Context())
	if err != nil || c.stops != 2 || c.workspaces[second].LatestBuild.Status != "stopped" || status[0].State != "running" {
		t.Fatalf("status=%+v err=%v stops=%d", status, err, c.stops)
	}
	c.workspaces[testWorkspace].LatestBuild.Status = "stopped"
	k.pods = nil
	status, err = e.Reconcile(t.Context())
	if err != nil || c.stops != 2 || status[0].State != "complete" {
		t.Fatalf("completion=%+v err=%v stops=%d", status, err, c.stops)
	}
}

func TestObservationAndStoreFailuresAreBothVisible(t *testing.T) {
	e, _, _, p, store := newFixture()
	p.err = errors.New("policy unavailable")
	failed := errors.New("storage unavailable")
	e.Store = &interruptedStore{MemoryStore: store, failure: failed}
	status, err := e.Reconcile(t.Context())
	if !errors.Is(err, p.err) || !errors.Is(err, failed) || status[0].LastError != err.Error() {
		t.Fatalf("status=%+v err=%v", status, err)
	}
}
