package homebackup

import (
	"context"
	"errors"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

type fakeSource struct {
	state policy.DesiredState
	err   error
	calls int32
}

func (f *fakeSource) DesiredState(context.Context, int64) (policy.DesiredState, error) {
	atomic.AddInt32(&f.calls, 1)
	return f.state, f.err
}

type fakeScanner struct {
	mu        sync.Mutex
	targets   []ScanTarget
	err       error
	block     chan struct{}
	active    int32
	maxActive int32
}

func (f *fakeScanner) Scan(_ context.Context, t ScanTarget) (Observation, error) {
	n := atomic.AddInt32(&f.active, 1)
	defer atomic.AddInt32(&f.active, -1)
	if n > atomic.LoadInt32(&f.maxActive) {
		atomic.StoreInt32(&f.maxActive, n)
	}
	f.mu.Lock()
	f.targets = append(f.targets, t)
	f.mu.Unlock()
	if f.block != nil {
		<-f.block
	}
	return Observation{}, f.err
}

func stateWith(users ...policy.User) policy.DesiredState {
	s := policy.DesiredState{}
	s.Users = users
	return s
}

func TestLoopOnlyReadyAutoBackupOwnersOnce(t *testing.T) {
	owner := testOwner
	src := &fakeSource{state: stateWith(
		policy.User{UserID: owner, Namespace: "ns", Home: policy.HomeProjection{Ready: true, BackupEnabled: true, BackupFrequency: "daily", Claim: "home"}},
		policy.User{UserID: "other", Namespace: "ns2", Home: policy.HomeProjection{Ready: true, BackupEnabled: true, BackupFrequency: "daily", Claim: "home2"}},
		policy.User{UserID: "manual", Namespace: "ns3", Home: policy.HomeProjection{Ready: true, BackupEnabled: true, BackupFrequency: "manual", Claim: "home3"}},
		policy.User{UserID: "not-ready", Namespace: "ns4", Home: policy.HomeProjection{Ready: false, BackupEnabled: true, BackupFrequency: "daily", Claim: "home4"}},
	)}
	sc := &fakeScanner{}
	ctx, cancel := context.WithCancel(context.Background())
	loop := &Loop{Scanner: sc, Source: src, Owners: []string{owner}, Interval: time.Hour, Now: func() time.Time { return time.Unix(1, 0) }}
	done := make(chan error, 1)
	go func() { done <- loop.Run(ctx) }()
	time.Sleep(20 * time.Millisecond)
	cancel()
	if err := <-done; !errors.Is(err, context.Canceled) {
		t.Fatalf("run: %v", err)
	}
	sc.mu.Lock()
	defer sc.mu.Unlock()
	if len(sc.targets) != 1 || sc.targets[0].OwnerID != owner || sc.targets[0].Claim != "home" {
		t.Fatalf("targets=%+v", sc.targets)
	}
}

func TestLoopSlowScanDoesNotOverlapAndCancelExits(t *testing.T) {
	src := &fakeSource{state: stateWith(policy.User{UserID: testOwner, Namespace: "ns", Home: policy.HomeProjection{Ready: true, BackupEnabled: true, BackupFrequency: "daily", Claim: "home"}})}
	sc := &fakeScanner{block: make(chan struct{})}
	ctx, cancel := context.WithCancel(context.Background())
	loop := &Loop{Scanner: sc, Source: src, Owners: []string{testOwner}, Interval: time.Millisecond}
	done := make(chan error, 1)
	go func() { done <- loop.Run(ctx) }()
	time.Sleep(30 * time.Millisecond)
	close(sc.block)
	cancel()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatalf("run: %v", err)
		}
	case <-time.After(time.Second):
		t.Fatal("loop did not exit")
	}
	if sc.maxActive > 1 {
		t.Fatalf("overlap: max=%d", sc.maxActive)
	}
}

func TestLoopErrorsContinueAndEmptyScopeRejected(t *testing.T) {
	src := &fakeSource{state: stateWith(policy.User{UserID: testOwner, Namespace: "ns", Home: policy.HomeProjection{Ready: true, BackupEnabled: true, BackupFrequency: "daily", Claim: "home"}})}
	sc := &fakeScanner{err: errors.New("read failed")}
	ctx, cancel := context.WithCancel(context.Background())
	loop := &Loop{Scanner: sc, Source: src, Owners: []string{testOwner}, Interval: time.Hour}
	done := make(chan error, 1)
	go func() { done <- loop.Run(ctx) }()
	time.Sleep(20 * time.Millisecond)
	cancel()
	<-done
	if len(sc.targets) != 1 {
		t.Fatalf("error stopped loop: %+v", sc.targets)
	}
	if err := (&Loop{Scanner: sc, Source: src}).Run(context.Background()); err == nil {
		t.Fatal("empty scope started")
	}
}

func TestLabDailyObserverOnlyWhenScopedAndNoPersonalSchedule(t *testing.T) {
	src := &fakeSource{state: stateWith(
		policy.User{UserID: testOwner, Home: policy.HomeProjection{Ready: true, Claim: "first", BackupFrequency: "manual"}},
		policy.User{UserID: "outsider", Home: policy.HomeProjection{Ready: true, Claim: "second"}},
		policy.User{UserID: "pending", Home: policy.HomeProjection{Claim: "pending"}},
		policy.User{UserID: "custom", Home: policy.HomeProjection{Ready: true, Claim: "third", BackupEnabled: true, BackupFrequency: "weekly"}},
	)}
	scanner := &fakeScanner{}
	observer := Loop{Scanner: scanner, Source: src, ObserveDaily: true}
	observer.scan(context.Background(), map[string]bool{testOwner: true, "pending": true, "custom": true}, time.Now)
	if len(scanner.targets) != 2 || !scanner.targets[0].PlatformDaily || scanner.targets[0].OwnerID != testOwner || scanner.targets[1].PlatformDaily || scanner.targets[1].OwnerID != "custom" {
		t.Fatal("daily observer selected the wrong scope or schedule")
	}
}
