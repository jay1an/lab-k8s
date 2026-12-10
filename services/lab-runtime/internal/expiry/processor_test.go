package expiry

import (
	"context"
	"errors"
	"testing"
	"time"
)

type fakeVerifier struct {
	decision Verification
	err      error
	raw      bool
}

func (f *fakeVerifier) Verify(ctx context.Context, c Candidate) (Verification, error) {
	if f.err != nil || f.raw {
		return f.decision, f.err
	}
	d := f.decision
	d.OwnerID, d.WorkspaceID, d.BuildID = c.OwnerID, c.WorkspaceID, c.BuildID
	d.ReservationID, d.GrantID, d.Namespace = c.ReservationID, c.GrantID, c.Namespace
	d.SpecRevision, d.ExpiresAt = c.SpecRevision, c.ExpiresAt
	if d.Action == "stop" {
		d.DependsOnExtra = true
		if d.ExtraCards == 0 {
			d.ExtraCards = c.BorrowedCards
		}
	}
	return d, nil
}

type fakeSource struct {
	snap Snapshot
	err  error
}

func (f *fakeSource) Candidates(ctx context.Context) (Snapshot, error) { return f.snap, f.err }

type fakeCoder struct {
	build       Build
	latestErr   error
	latestCalls int
	stops       int
	stopErr     error
	stopID      string
}

func (f *fakeCoder) LatestBuild(ctx context.Context, ws string) (Build, error) {
	f.latestCalls++
	return f.build, f.latestErr
}
func (f *fakeCoder) Stop(ctx context.Context, ws, expected string) (string, error) {
	f.stops++
	if f.stopErr != nil {
		return "", f.stopErr
	}
	if f.stopID == "" {
		f.stopID = "stop-" + expected
	}
	return f.stopID, nil
}

type fakeObserver struct {
	gone bool
	err  error
}

func (f *fakeObserver) PodsGone(ctx context.Context, ns, ws, build string) (bool, error) {
	return f.gone, f.err
}

func candidate(now time.Time) Candidate {
	return Candidate{OwnerID: "owner", WorkspaceID: "ws", Namespace: "ns",
		BuildID: "build-1", ReservationID: "res", GrantID: "grant", SpecRevision: 1,
		ExpiresAt: now.Add(-time.Minute), BorrowedCards: 1}
}

func proc(now time.Time, src *fakeSource, coder *fakeCoder, obs *fakeObserver) *Processor {
	return &Processor{Source: src, Coder: coder, Observer: obs,
		Verifier: &fakeVerifier{decision: Verification{Action: "stop", Version: 1, ExpiresAt: now.Add(-time.Minute)}},
		Scope:    Scope{AllowAll: true}, Enabled: true, Now: func() time.Time { return now }}
}

func TestExpiredExtraStopsOnceAndObservability(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	obs := &fakeObserver{gone: true}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, obs)
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stops=%d", coder.stops)
	}
	if s := p.Statuses(); len(s) != 1 || s[0].State != StateStopped {
		t.Fatalf("status=%+v", s)
	}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("second reconcile stopped again: %d", coder.stops)
	}
}

func TestRenewedLeaseIsNotStopped(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	c.ExpiresAt = now.Add(time.Hour)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatalf("renewed lease stopped")
	}
}

func TestBaseEntitlementCoverageConvertsWithoutStop(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
	p.Verifier = &fakeVerifier{decision: Verification{Action: "converted", Version: 2}}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatalf("base-covered workspace stopped")
	}
	if s := p.Statuses(); s[0].State != StateConverted {
		t.Fatalf("status=%+v", s)
	}
}

func TestStopFailureIsVisibleAndRetryable(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}, stopErr: errors.New("coder 503")}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: false})
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	s := p.Statuses()
	if len(s) != 1 || s[0].State != StateFailed || s[0].Error == "" {
		t.Fatalf("status=%+v", s)
	}
	coder.stopErr = nil
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 2 {
		t.Fatalf("retry did not run: %d", coder.stops)
	}
}

func TestStaleBuildIsNotStopped(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: "newer-build"}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatalf("stale build stopped")
	}
	if s := p.Statuses(); s[0].State != StateSkipped {
		t.Fatalf("status=%+v", s)
	}
}

func TestDisabledByDefault(t *testing.T) {
	p := &Processor{Enabled: false}
	if _, err := p.Reconcile(context.Background()); !errors.Is(err, ErrDisabled) {
		t.Fatalf("err=%v", err)
	}
}

func TestAcceptedStopWithObserverErrorIsNotSubmittedTwice(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	obs := &fakeObserver{err: errors.New("scan unavailable")}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, obs)
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("stops=%d", coder.stops)
	}
	if s := p.Statuses(); s[0].State != StateStopping || s[0].Error == "" {
		t.Fatalf("status=%+v", s)
	}
	obs.err = nil
	obs.gone = true
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("observer retry submitted stop again: %d", coder.stops)
	}
	if s := p.Statuses(); s[0].State != StateStopped {
		t.Fatalf("status=%+v", s)
	}
}

func TestVerifierOverridesSingleCardBaseOccupiedElsewhere(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
	p.Verifier = &fakeVerifier{decision: Verification{Action: "stop", Version: 9, BuildID: c.BuildID, ExpiresAt: now.Add(-time.Minute)}}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("candidate borrowed card was incorrectly converted; stops=%d", coder.stops)
	}
}

func TestMalformedCandidateAndVerifierFailureNeverStop(t *testing.T) {
	now := time.Unix(1000, 0)
	bad := candidate(now)
	bad.Namespace = ""
	coder := &fakeCoder{build: Build{ID: bad.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{bad}}}, coder, &fakeObserver{gone: true})
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatalf("malformed candidate stopped")
	}
	if s := p.Statuses(); len(s) != 1 || s[0].State != StateFailed {
		t.Fatalf("status=%+v", s)
	}

	good := candidate(now)
	p = proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{good}}}, coder, &fakeObserver{gone: true})
	p.Verifier = &fakeVerifier{err: errors.New("policy unavailable")}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatalf("verifier failure stopped")
	}
}

func TestBareStopActionNeverStops(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
	p.Verifier = &fakeVerifier{raw: true, decision: Verification{Action: "stop"}}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 0 {
		t.Fatalf("bare action stop called Coder %d times", coder.stops)
	}
	if s := p.Statuses(); len(s) != 1 || s[0].State != StateFailed {
		t.Fatalf("status=%+v", s)
	}
}

func TestPolicyStopForTwoCardWorkspaceWaitsForPodExit(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	c.GPUCards = 2
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	obs := &fakeObserver{gone: false}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, obs)
	p.Verifier = &fakeVerifier{decision: Verification{Action: "stop", Version: 1, ExpiresAt: c.ExpiresAt, DependsOnExtra: true}}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("two-card whole-workspace stop calls=%d", coder.stops)
	}
	if s := p.Statuses(); s[0].State != StateStopping {
		t.Fatalf("must not confirm release before Pod exit: %+v", s)
	}
	obs.gone = true
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("second stop submitted: %d", coder.stops)
	}
	if s := p.Statuses(); s[0].State != StateStopped {
		t.Fatalf("status=%+v", s)
	}
}

func TestDuplicateCandidatesStopOnlyOnce(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c, c}}}, coder, &fakeObserver{gone: true})
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("duplicate candidate stopped %d times", coder.stops)
	}
}

func TestPolicyStopWithBaseFreeButBorrowedExtraStillStops(t *testing.T) {
	now := time.Unix(1000, 0)
	c := candidate(now)
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
	p.Verifier = &fakeVerifier{decision: Verification{Action: "stop", Version: 1, ExpiresAt: c.ExpiresAt, DependsOnExtra: true, ExtraCards: 1, BaseUsedOther: 0}}
	if _, err := p.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("Policy stop with free base was ignored; stops=%d", coder.stops)
	}
}

func TestStopRequiresBorrowConfirmationAndMatchingCount(t *testing.T) {
	now := time.Unix(1000, 0)
	cases := []struct {
		name     string
		borrowed int
		decision Verification
	}{
		{"depends-false", 1, Verification{Action: "stop", DependsOnExtra: false, ExtraCards: 1}},
		{"missing-extra", 1, Verification{Action: "stop", DependsOnExtra: true, ExtraCards: 0}},
		{"wrong-extra", 1, Verification{Action: "stop", DependsOnExtra: true, ExtraCards: 2}},
		{"missing-borrowed", 0, Verification{Action: "stop", DependsOnExtra: true, ExtraCards: 0}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			c := candidate(now)
			c.BorrowedCards = tc.borrowed
			coder := &fakeCoder{build: Build{ID: c.BuildID}}
			p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
			p.Verifier = &fakeVerifier{raw: true, decision: tc.decision}
			if _, err := p.Reconcile(context.Background()); err != nil {
				t.Fatal(err)
			}
			if coder.stops != 0 {
				t.Fatalf("%s stop calls=%d want 0", tc.name, coder.stops)
			}
		})
	}
}

func TestExpiryScopeExcludesOtherOwnerWorkspaceAndBuild(t *testing.T) {
	now := time.Unix(1000, 0)
	for name, mutate := range map[string]func(*Candidate){
		"other-owner":     func(c *Candidate) { c.OwnerID = "other-owner" },
		"other-workspace": func(c *Candidate) { c.WorkspaceID = "other-ws" },
		"other-build":     func(c *Candidate) { c.BuildID = "other-build" },
	} {
		t.Run(name, func(t *testing.T) {
			c := candidate(now)
			mutate(&c)
			coder := &fakeCoder{build: Build{ID: c.BuildID}}
			p := proc(now, &fakeSource{snap: Snapshot{Version: 1, Candidates: []Candidate{c}}}, coder, &fakeObserver{gone: true})
			p.Scope = NewScope([]string{"owner"}, []string{"ws"}, []string{"build-1"})
			if _, err := p.Reconcile(context.Background()); err != nil {
				t.Fatal(err)
			}
			if coder.stops != 0 {
				t.Fatalf("%s outside scope stopped", name)
			}
		})
	}
}
