package leader

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
)

type fakeAPI struct {
	mu           sync.Mutex
	lease        map[string]any // nil until created
	rv           int
	createStatus int // when set, POST returns this status instead of creating
}

func (f *fakeAPI) server(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		switch r.Method {
		case http.MethodGet:
			if f.lease == nil {
				http.NotFound(w, r)
				return
			}
			_ = json.NewEncoder(w).Encode(f.lease)
		case http.MethodPost:
			if f.createStatus != 0 {
				w.WriteHeader(f.createStatus)
				_, _ = w.Write([]byte(`{"message":"synthetic create failure"}`))
				return
			}
			if f.lease != nil {
				w.WriteHeader(http.StatusConflict)
				_, _ = w.Write([]byte(`{"message":"already exists"}`))
				return
			}
			f.rv++
			body := map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			body["metadata"].(map[string]any)["resourceVersion"] = "1"
			f.lease = body
			w.WriteHeader(http.StatusCreated)
			_ = json.NewEncoder(w).Encode(f.lease)
		case http.MethodPut:
			body := map[string]any{}
			_ = json.NewDecoder(r.Body).Decode(&body)
			meta := body["metadata"].(map[string]any)
			current, _ := f.lease["metadata"].(map[string]any)
			if current == nil || meta["resourceVersion"] != current["resourceVersion"] {
				w.WriteHeader(http.StatusConflict)
				_, _ = w.Write([]byte(`{"message":"conflict"}`))
				return
			}
			f.rv++
			meta["resourceVersion"] = time.Now().Format("150405.000000001")
			f.lease = body
			_ = json.NewEncoder(w).Encode(f.lease)
		default:
			http.NotFound(w, r)
		}
	}))
}

func newElector(t *testing.T, api *fakeAPI, identity string, now time.Time) (*Elector, *httptest.Server) {
	t.Helper()
	server := api.server(t)
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	return &Elector{
		Client: client, Namespace: "lab-runtime-system", Name: "lab-runtime",
		Identity: identity, LeaseDuration: 30 * time.Second,
		Now: func() time.Time { return now },
	}, server
}

func TestAcquireCreatesThenRenews(t *testing.T) {
	api := &fakeAPI{}
	now := time.Date(2026, 11, 14, 0, 0, 0, 0, time.UTC)
	elector, server := newElector(t, api, "pod-a", now)
	defer server.Close()

	ok, err := elector.Acquire(context.Background())
	if err != nil || !ok {
		t.Fatalf("first acquire: %v %v", ok, err)
	}
	ok, err = elector.Acquire(context.Background())
	if err != nil || !ok {
		t.Fatalf("renew: %v %v", ok, err)
	}
	holder, renew, _ := leaseFields(api.lease)
	if holder != "pod-a" || !renew.Equal(now) {
		t.Fatalf("holder=%s renew=%v", holder, renew)
	}
}

func TestAnotherReplicaCannotTakeAFreshLease(t *testing.T) {
	api := &fakeAPI{}
	now := time.Date(2026, 11, 14, 0, 0, 0, 0, time.UTC)
	a, serverA := newElector(t, api, "pod-a", now)
	defer serverA.Close()
	if ok, _ := a.Acquire(context.Background()); !ok {
		t.Fatal("pod-a should acquire")
	}
	b, serverB := newElector(t, api, "pod-b", now.Add(5*time.Second))
	defer serverB.Close()
	if ok, err := b.Acquire(context.Background()); ok || err != nil {
		t.Fatalf("pod-b must not take a fresh lease: %v %v", ok, err)
	}
}

func TestExpiredLeaseIsTakenOver(t *testing.T) {
	api := &fakeAPI{}
	now := time.Date(2026, 11, 14, 0, 0, 0, 0, time.UTC)
	a, serverA := newElector(t, api, "pod-a", now)
	defer serverA.Close()
	if ok, _ := a.Acquire(context.Background()); !ok {
		t.Fatal("pod-a should acquire")
	}
	b, serverB := newElector(t, api, "pod-b", now.Add(2*time.Minute))
	defer serverB.Close()
	ok, err := b.Acquire(context.Background())
	if err != nil || !ok {
		t.Fatalf("an expired lease must be takeoverable: %v %v", ok, err)
	}
	holder, _, _ := leaseFields(api.lease)
	if holder != "pod-b" {
		t.Fatalf("holder = %s", holder)
	}
	if ok, _ := a.Acquire(context.Background()); ok {
		t.Fatal("the old holder must lose the lease")
	}
}

func TestNonConflictCreateFailureIsReturned(t *testing.T) {
	api := &fakeAPI{createStatus: http.StatusForbidden}
	elector, server := newElector(t, api, "a", time.Date(2026, 11, 18, 4, 0, 30, 0, time.UTC))
	defer server.Close()
	leader, err := elector.Acquire(context.Background())
	if err == nil {
		t.Fatal("a 403 on create must not be swallowed as a race")
	}
	if leader {
		t.Fatal("a failed create cannot acquire leadership")
	}
	if !strings.Contains(err.Error(), "403") {
		t.Fatalf("error should name the real status, got %v", err)
	}
}
