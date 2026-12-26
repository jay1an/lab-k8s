package leader

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
)

// One process can lose and regain the lease while its old task, backup and
// observation loops are still shutting down. The next writer must wait.
func TestReacquireWaitsForWriterExit(t *testing.T) {
	api := &fakeAPI{}
	e, server := newElector(t, api, "worker", time.Now())
	defer server.Close()
	e.RenewInterval = 20 * time.Millisecond
	ctx, cancel := context.WithTimeout(t.Context(), 3*time.Second)
	defer cancel()
	calls := make(chan int32, 4)
	stopping := make(chan struct{})
	release := make(chan struct{})
	var once sync.Once
	drain := func() { once.Do(func() { close(release) }) }
	defer drain()
	var starts atomic.Int32
	done := make(chan error, 1)
	go func() {
		done <- e.Run(ctx, func(run context.Context) error {
			n := starts.Add(1)
			calls <- n
			<-run.Done()
			if n == 1 {
				close(stopping)
				<-release
			}
			return run.Err()
		})
	}()
	wait := func() {
		t.Helper()
		select {
		case <-calls:
		case <-ctx.Done():
			t.Fatal("writer did not start")
		}
	}
	holder := func(id string) {
		api.mu.Lock()
		defer api.mu.Unlock()
		api.lease["spec"].(map[string]any)["holderIdentity"] = id
	}
	wait()
	holder("other")
	select {
	case <-stopping:
	case <-ctx.Done():
		t.Fatal("writer was not cancelled")
	}
	holder("worker")
	select {
	case <-calls:
		t.Fatal("reacquired while old writer was still draining")
	case <-time.After(5 * e.RenewInterval):
	}
	drain()
	wait()
	cancel()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("election did not stop")
	}
}

func TestUnexpectedWriterExitRetriesOnlyAfterRenewal(t *testing.T) {
	api := &fakeAPI{}
	e, server := newElector(t, api, "worker", time.Now())
	defer server.Close()
	e.RenewInterval = 20 * time.Millisecond
	ctx, cancel := context.WithTimeout(t.Context(), time.Second)
	defer cancel()
	var starts atomic.Int32
	err := e.Run(ctx, func(run context.Context) error {
		if starts.Add(1) == 1 {
			return errors.New("temporary failure")
		}
		cancel()
		return run.Err()
	})
	if !errors.Is(err, context.Canceled) || starts.Load() != 2 {
		t.Fatalf("starts=%d err=%v", starts.Load(), err)
	}
	api.mu.Lock()
	defer api.mu.Unlock()
	if api.rv < 2 {
		t.Fatal("restarted without renewing the lease")
	}
}

// A blocked API must not keep a local writer working beyond its lease.
func TestRenewalStallCancelsWriterBeforeExpiry(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 3*time.Second)
	defer cancel()
	var reads atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case http.MethodGet:
			if reads.Add(1) == 1 {
				http.NotFound(w, r)
				return
			}
			select {
			case <-r.Context().Done():
			case <-ctx.Done():
			}
		case http.MethodPost:
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusCreated)
			_, _ = w.Write([]byte(`{}`))
		default:
			t.Errorf("unexpected method %s", r.Method)
			w.WriteHeader(http.StatusBadRequest)
		}
	}))
	defer server.Close()
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	e := Elector{Client: client, Namespace: "test", Name: "lease", Identity: "writer",
		LeaseDuration: time.Second, RenewInterval: 100 * time.Millisecond}
	start := time.Now()
	var stopped atomic.Bool
	err = e.Run(ctx, func(run context.Context) error {
		<-run.Done()
		cancel()
		stopped.Store(true)
		return run.Err()
	})
	if !errors.Is(err, context.Canceled) || !stopped.Load() || reads.Load() < 2 {
		t.Fatalf("writer did not stop on stalled renewal: reads=%d stopped=%v err=%v", reads.Load(), stopped.Load(), err)
	}
	if elapsed := time.Since(start); elapsed >= e.LeaseDuration {
		t.Fatalf("writer remained active until %v (lease %v)", elapsed, e.LeaseDuration)
	}
}

func TestRenewalIntervalRequiresTimeToStop(t *testing.T) {
	e := Elector{LeaseDuration: time.Second, RenewInterval: time.Second}
	if err := e.Run(t.Context(), nil); err == nil {
		t.Fatal("renewal at expiry leaves no time for stopping")
	}
}
