package main

import (
	"context"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/homebackup"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/leader"
	"lab.example.org/lab-runtime/internal/policy"
)

func TestHomeBackupObserverConfig(t *testing.T) {
	base := config{homeBackupObserveEnable: true, mode: "controller", storagePolicyURL: "http://storage", storageTokenFile: "/token", homeBackupObserveOwners: "owner-a", homeBackupObserveInterval: time.Minute}
	storage := policy.New("http://storage", "token")
	if _, err := homeBackupObserverConfig(base, storage); err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*config){
		"no-url":       func(c *config) { c.storagePolicyURL = "" },
		"no-token":     func(c *config) { c.storageTokenFile = "" },
		"no-owner":     func(c *config) { c.homeBackupObserveOwners = "" },
		"bad-interval": func(c *config) { c.homeBackupObserveInterval = 0 },
		"wrong-mode":   func(c *config) { c.mode = "admission" },
	} {
		t.Run(name, func(t *testing.T) {
			c := base
			mutate(&c)
			if _, err := homeBackupObserverConfig(c, storage); err == nil {
				t.Fatal("incomplete observation config accepted")
			}
		})
	}
	off := base
	off.homeBackupObserveEnable = false
	if owners, err := homeBackupObserverConfig(off, nil); err != nil || owners != nil {
		t.Fatalf("disabled config started: %v %v", owners, err)
	}
}

type leaseTestSource struct{}

func (leaseTestSource) DesiredState(context.Context, int64) (policy.DesiredState, error) {
	return policy.DesiredState{Users: []policy.User{{UserID: "11111111-1111-4111-8111-111111111111", Namespace: "ns", Home: policy.HomeProjection{Ready: true, BackupEnabled: true, BackupFrequency: "daily", Claim: "home"}}}}, nil
}

type leaseTestScanner struct {
	started     chan struct{}
	active, max int32
	once        sync.Once
}

func (s *leaseTestScanner) Scan(ctx context.Context, _ homebackup.ScanTarget) (homebackup.Observation, error) {
	n := atomic.AddInt32(&s.active, 1)
	defer atomic.AddInt32(&s.active, -1)
	for {
		old := atomic.LoadInt32(&s.max)
		if n <= old || atomic.CompareAndSwapInt32(&s.max, old, n) {
			break
		}
	}
	s.once.Do(func() { close(s.started) })
	<-ctx.Done()
	return homebackup.Observation{}, ctx.Err()
}

func TestLeaderLoopsStartAndStopWithinLease(t *testing.T) {
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	run := func(ctx context.Context) error { <-ctx.Done(); return ctx.Err() }
	for i := 0; i < 2; i++ {
		ctx, cancel := context.WithCancel(context.Background())
		sc := &leaseTestScanner{started: make(chan struct{})}
		loop := &homebackup.Loop{Scanner: sc, Source: leaseTestSource{}, Owners: []string{"11111111-1111-4111-8111-111111111111"}, Interval: time.Hour}
		done := make(chan error, 1)
		go func() { done <- runLeaderLoops(ctx, loop, nil, time.Minute, logger, run) }()
		select {
		case <-sc.started:
		case <-time.After(time.Second):
			t.Fatal("observer did not start under lease")
		}
		cancel()
		select {
		case <-done:
		case <-time.After(time.Second):
			t.Fatal("leader loops did not exit")
		}
		if atomic.LoadInt32(&sc.active) != 0 || atomic.LoadInt32(&sc.max) != 1 {
			t.Fatalf("scan overlap after lease end: active=%d max=%d", sc.active, sc.max)
		}
	}
}

// Exercise the same observer across two elections, including cancellation of
// an in-flight scan when another replica takes the Lease.
type electionScanner struct{ events chan string }

func (s electionScanner) Scan(ctx context.Context, _ homebackup.ScanTarget) (homebackup.Observation, error) {
	s.events <- "start"
	<-ctx.Done()
	s.events <- "stop"
	return homebackup.Observation{}, ctx.Err()
}

func TestObserverReelection(t *testing.T) {
	var ours atomic.Bool
	ours.Store(true)
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodPut {
			fmt.Fprint(w, "{}")
			return
		}
		holder := "other"
		if ours.Load() {
			holder = "local"
		}
		fmt.Fprintf(w, `{"metadata":{"resourceVersion":"1"},"spec":{"holderIdentity":%q,"renewTime":%q,"leaseDurationSeconds":30}}`, holder, time.Now().UTC().Format(time.RFC3339Nano))
	}))
	defer api.Close()
	client, err := kube.New(api.URL, "synthetic", nil)
	if err != nil {
		t.Fatal(err)
	}
	logger := slog.New(slog.NewTextHandler(io.Discard, nil))
	elector := leader.Elector{Client: client, Namespace: "test", Name: "runtime", Identity: "local", LeaseDuration: 30 * time.Second, RenewInterval: 20 * time.Millisecond, Logger: logger}
	events := make(chan string, 8)
	observer := &homebackup.Loop{Source: leaseTestSource{}, Scanner: electionScanner{events}, Owners: []string{"11111111-1111-4111-8111-111111111111"}, Interval: time.Hour}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	done := make(chan struct{})
	go func() {
		defer close(done)
		elector.Run(ctx, func(lease context.Context) error {
			return runLeaderLoops(lease, observer, nil, time.Minute, logger, func(c context.Context) error { <-c.Done(); return c.Err() })
		})
	}()
	expect := func(want string) {
		t.Helper()
		select {
		case got := <-events:
			if got != want {
				t.Fatalf("got %s, want %s", got, want)
			}
		case <-time.After(time.Second):
			t.Fatalf("missing %s", want)
		}
	}
	expect("start")
	ours.Store(false)
	expect("stop")
	ours.Store(true)
	expect("start")
	cancel()
	expect("stop")
	<-done
}
