package policy

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

const testUser = "11111111-1111-4111-8111-111111111111"

func sampleState() DesiredState {
	return DesiredState{
		APIVersion: "lab.internal/v1", Kind: "DesiredState", Version: 1,
		GeneratedAt: time.Date(2026, 11, 14, 0, 0, 0, 0, time.UTC), Revision: 7,
		Users: []User{{
			UserID: testUser, Username: "alice", Status: "active", Tier: "basic",
			Namespace: "coder-u-" + testUser, OwnerLabel: testUser,
			Quota:      QuotaProjection{CPUMillicores: 8000, MemoryBytes: 32 << 30, Pods: 2},
			Home:       HomeProjection{Claim: HomeClaimFor(testUser), Ready: false},
			Scratch:    ScratchProjection{Enabled: false},
			Workspaces: []WorkspaceProjection{{ID: "22222222-2222-4222-8222-222222222222", State: "running", SpecRevision: 3}},
			Revision:   4,
		}},
	}
}

func TestDesiredStateDecodesFrozenShape(t *testing.T) {
	state := sampleState()
	state.Provisioner.Namespace = "lab-coder-official"
	state.Provisioner.ServiceAccount = "coder"
	state.Coder.Namespace = "lab-coder-official"
	state.Coder.ServicePort = 18443
	raw, err := json.Marshal(state)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), `"ephemeral_storage_bytes":0`) {
		t.Fatalf("zero quota must be serialised explicitly: %s", raw)
	}
	decoded := DesiredState{}
	if err := json.Unmarshal(raw, &decoded); err != nil {
		t.Fatal(err)
	}
	if err := decoded.Validate(); err != nil {
		t.Fatalf("validate: %v", err)
	}
	if decoded.Users[0].Quota.GPUTotal != 0 || decoded.Users[0].Home.Ready {
		t.Fatalf("decoded = %+v", decoded.Users[0])
	}
}

func TestValidateRejectsContractViolations(t *testing.T) {
	base := func() DesiredState {
		s := sampleState()
		s.Provisioner.Namespace = "lab-coder-official"
		s.Provisioner.ServiceAccount = "coder"
		s.Coder.Namespace = "lab-coder-official"
		s.Coder.ServicePort = 18443
		return s
	}
	cases := map[string]func(*DesiredState){
		"wrong api version":   func(s *DesiredState) { s.APIVersion = "v0" },
		"zero revision":       func(s *DesiredState) { s.Revision = 0 },
		"no provisioner":      func(s *DesiredState) { s.Provisioner.ServiceAccount = "" },
		"truncated namespace": func(s *DesiredState) { s.Users[0].Namespace = "coder-u-11111111" },
		"negative cpu":        func(s *DesiredState) { s.Users[0].Quota.CPUMillicores = -1 },
		"gpu split":           func(s *DesiredState) { s.Users[0].Quota.GPUStandard = 2 },
		"ready without claim": func(s *DesiredState) { s.Users[0].Home.Ready = true; s.Users[0].Home.Claim = "" },
		"foreign claim":       func(s *DesiredState) { s.Users[0].Home.Claim = "home-someone-else" },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			state := base()
			mutate(&state)
			if err := state.Validate(); err == nil {
				t.Fatal("expected validation to fail")
			}
		})
	}
}

func TestClientUsesBearerAndFrozenPaths(t *testing.T) {
	var gotAuth, gotPath, gotQuery string
	var report map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth = r.Header.Get("Authorization")
		gotPath = r.URL.Path
		gotQuery = r.URL.RawQuery
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/internal/v1/runtime/desired-state":
			_ = json.NewEncoder(w).Encode(sampleState())
		case "/internal/v1/runtime/namespaces":
			body, _ := io.ReadAll(r.Body)
			_ = json.Unmarshal(body, &report)
			w.WriteHeader(http.StatusAccepted)
			_, _ = w.Write([]byte(`{"accepted":1,"rejected":0,"revision":7}`))
		case "/internal/v1/runtime/observations":
			w.WriteHeader(http.StatusAccepted)
			_, _ = w.Write([]byte(`{"accepted":1,"drifts":[]}`))
		case "/internal/v1/workspaces/22222222-2222-4222-8222-222222222222/released":
			_, _ = w.Write([]byte(`{"released":true}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	client := New(server.URL, "runtime-token")
	state, err := client.DesiredState(context.Background(), 5)
	if err != nil {
		t.Fatalf("desired state: %v", err)
	}
	if gotAuth != "Bearer runtime-token" {
		t.Fatalf("authorization = %q", gotAuth)
	}
	if gotPath != "/internal/v1/runtime/desired-state" || gotQuery != "revision_after=5" {
		t.Fatalf("path=%q query=%q", gotPath, gotQuery)
	}
	if state.Revision != 7 {
		t.Fatalf("revision = %d", state.Revision)
	}

	ack, err := client.ReportNamespaces(context.Background(), []NamespaceStatus{{UserID: testUser, Namespace: "coder-u-" + testUser, Ready: true, Applied: 6}})
	if err != nil {
		t.Fatalf("report namespaces: %v", err)
	}
	if ack.Accepted != 1 || ack.Revision != 7 {
		t.Fatalf("ack = %+v", ack)
	}
	if report["kind"] != "NamespaceStatusReport" {
		t.Fatalf("report body = %v", report)
	}

	if _, err := client.ReportObservations(context.Background(), []Observation{{
		WorkspaceID: "22222222-2222-4222-8222-222222222222", CoderUserID: testUser,
		Namespace: "coder-u-" + testUser, Kind: "pod", State: "running",
		ObservedAt: time.Now().UTC(), Source: "kubernetes",
	}}); err != nil {
		t.Fatalf("observations: %v", err)
	}

	released, err := client.ReleaseWorkspace(context.Background(), ReleasedRequest{
		WorkspaceID: "22222222-2222-4222-8222-222222222222", CoderUserID: testUser,
		Namespace: "coder-u-" + testUser, BuildID: "33333333-3333-4333-8333-333333333333",
		ReservationID: "44444444-4444-4444-8444-444444444444", SpecRevision: 1,
		ObjectUID: "abcdef01-2345-6789-abcd-ef0123456789", Reason: "stopped",
		ObservedAt: time.Now().UTC(), ScanID: "55555555-5555-4555-8555-555555555555",
	})
	if err != nil || !released {
		t.Fatalf("release: %v %v", released, err)
	}
}

func TestAuthorizationFailureIsATypedError(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusUnauthorized)
		_, _ = w.Write([]byte(`{"code":"UNAUTHENTICATED","message":"token invalid"}`))
	}))
	defer server.Close()
	client := New(server.URL, "bad")
	_, err := client.DesiredState(context.Background(), 0)
	pErr, ok := err.(*Error)
	if !ok || pErr.Status != http.StatusUnauthorized {
		t.Fatalf("expected a typed 401, got %v", err)
	}
}

func TestNotModifiedIsDistinguishable(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNotModified)
	}))
	defer server.Close()
	client := New(server.URL, "t")
	_, err := client.DesiredState(context.Background(), 9)
	if err != ErrNotModified {
		t.Fatalf("err = %v", err)
	}
}
