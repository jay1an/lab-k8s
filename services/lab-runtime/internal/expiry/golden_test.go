package expiry

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
	"time"
)

func TestActualW2CandidateAndVerdictWire(t *testing.T) {
	candidates, err := os.ReadFile("testdata/candidates.json")
	if err != nil {
		t.Fatal(err)
	}
	verdict, err := os.ReadFile("testdata/verdict.json")
	if err != nil {
		t.Fatal(err)
	}
	var gotVerifyPath string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/internal/v1/gpu/extra-expirations":
			_, _ = w.Write(candidates)
		case "/internal/v1/gpu/extra-lease/verify":
			gotVerifyPath = r.URL.Path
			_, _ = w.Write(verdict)
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()
	src := NewHTTPCandidateSource(srv.URL, "runtime")
	snap, err := src.Candidates(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	if len(snap.Candidates) != 1 || snap.Candidates[0].GPUCards != 1 || snap.Candidates[0].BorrowedCards != 1 || snap.Candidates[0].BuildID == "" {
		t.Fatalf("snapshot=%+v", snap)
	}
	v := NewHTTPVerifier(srv.URL, "runtime")
	got, err := v.Verify(t.Context(), snap.Candidates[0])
	if err != nil {
		t.Fatal(err)
	}
	if gotVerifyPath != "/internal/v1/gpu/extra-lease/verify" {
		t.Fatalf("path=%q", gotVerifyPath)
	}
	if got.Action != "stop" || !got.DependsOnExtra || got.BaseUsedOther != 1 || got.BaseLimitCards != 1 || got.SpecRevision != 1 {
		t.Fatalf("verdict=%+v", got)
	}
	var raw map[string]any
	_ = json.Unmarshal(verdict, &raw)
	if raw["reason"] != "depends_on_extra" {
		t.Fatalf("golden reason=%v", raw["reason"])
	}
}

func TestActualFullVerdictDrivesExactlyOneStop(t *testing.T) {
	candidates, _ := os.ReadFile("testdata/candidates.json")
	verdict, _ := os.ReadFile("testdata/verdict.json")
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/internal/v1/gpu/extra-lease/verify" {
			_, _ = w.Write(verdict)
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()
	var snap Snapshot
	if err := json.Unmarshal(candidates, &snap); err != nil {
		t.Fatal(err)
	}
	c := snap.Candidates[0]
	coder := &fakeCoder{build: Build{ID: c.BuildID}}
	p := &Processor{Source: &fakeSource{snap: snap}, Coder: coder,
		Verifier: NewHTTPVerifier(srv.URL, "runtime"), Observer: &fakeObserver{gone: true},
		Scope: Scope{AllowAll: true}, Enabled: true, Now: func() time.Time { return c.ExpiresAt.Add(time.Minute) }}
	if _, err := p.Reconcile(t.Context()); err != nil {
		t.Fatal(err)
	}
	if coder.stops != 1 {
		t.Fatalf("actual full verdict stop calls=%d want 1 statuses=%+v", coder.stops, p.Statuses())
	}
}
