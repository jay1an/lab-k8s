package desired

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func fullState() *State {
	return &State{
		Version: 1,
		Provisioner: Provisioner{
			Namespace:      "lab-coder-pilot",
			ServiceAccount: "coder",
		},
		Coder: Coder{Namespace: "lab-coder-pilot", ServicePort: 18443},
		Users: []User{{
			UserID:   "585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
			Username: "alice",
			Status:   StatusActive,
			Tier:     TierGPU,
			Quota: Quota{
				CPUMillicores: 24000,
				MemoryBytes:   103079215104,
				GPUTotal:      2,
				GPUStandard:   2,
				Pods:          4,
			},
			Home:    Home{Claim: "home-alice", Volume: "pv-home-alice", Ready: true},
			Scratch: Scratch{StorageClass: "scratch-local", MaxGiB: 200},
			Workspaces: []Workspace{
				{ID: "06363c30-4869-437a-bc36-b40b36500fe7", State: "running"},
			},
		}},
	}
}

func TestValidateAcceptsWellFormedState(t *testing.T) {
	if err := fullState().Validate(); err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// A brand new account has no home yet: the namespace and the zero budget
	// must still be projectable.
	bootstrap := fullState()
	bootstrap.Users[0].Home = Home{}
	bootstrap.Users[0].Quota = Quota{}
	bootstrap.Users[0].HomeReady = false
	if err := bootstrap.Validate(); err != nil {
		t.Fatalf("a user without a home must still validate: %v", err)
	}
}

func TestValidateRejects(t *testing.T) {
	cases := map[string]func(*State){
		"non uuid user id":    func(s *State) { s.Users[0].UserID = "alice" },
		"unknown tier":        func(s *State) { s.Users[0].Tier = "root" },
		"unknown status":      func(s *State) { s.Users[0].Status = "gone" },
		"bad username":        func(s *State) { s.Users[0].Username = "../etc" },
		"duplicate claim":     func(s *State) { s.Users = append(s.Users, s.Users[0]) },
		"negative revision":   func(s *State) { s.Users[0].Revision = -1 },
		"gpu split mismatch":  func(s *State) { s.Users[0].Quota.GPUStandard = 1 },
		"negative cpu":        func(s *State) { s.Users[0].Quota.CPUMillicores = -1 },
		"bad provisioner ns":  func(s *State) { s.Provisioner.Namespace = "Bad_NS" },
		"missing coder ns":    func(s *State) { s.Coder.Namespace = "" },
		"preview home claim":  func(s *State) { s.Users[0].Home.Claim = "coder-template-preview-only" },
		"bad workspace id":    func(s *State) { s.Users[0].Workspaces[0].ID = "w1" },
		"unsupported version": func(s *State) { s.Version = 2 },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			state := fullState()
			mutate(state)
			if err := state.Validate(); err == nil {
				t.Fatal("expected validation to fail")
			}
		})
	}
}

func TestNamespaceRoundTrip(t *testing.T) {
	const id = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
	ns := Namespace(id)
	if ns != "coder-u-"+id {
		t.Fatalf("namespace = %s", ns)
	}
	got, ok := UserFromNamespace(ns)
	if !ok || got != id {
		t.Fatalf("round trip = %q %v", got, ok)
	}
	for _, foreign := range []string{"lab-coder-pilot-ws", "coder-u-alice", "coder-u-", "u-" + id} {
		if _, ok := UserFromNamespace(foreign); ok {
			t.Errorf("namespace %q must not be accepted as a managed user namespace", foreign)
		}
	}
}

func TestHashChangesWithBudget(t *testing.T) {
	user := fullState().Users[0]
	before := user.Hash()
	user.Quota.GPUTotal = 4
	user.Quota.GPUStandard = 4
	if user.Hash() == before {
		t.Fatal("hash must change when the projected budget changes")
	}
}

func TestFileSourceRejectsUnknownFields(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "state.json")
	body := `{"version":1,"provisioner":{"namespace":"lab-coder-pilot","service_account":"coder"},"coder":{"namespace":"lab-coder-pilot","service_port":18443},"users":[],"unexpected":true}`
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := (FileSource{Path: path}).Load(context.Background()); err == nil {
		t.Fatal("expected unknown fields to be rejected")
	}
}

func TestFileSourceLoadsValidState(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "state.json")
	body := `{"version":1,"generated_at":"2026-11-13T13:00:00Z","provisioner":{"namespace":"lab-coder-pilot","service_account":"coder"},"coder":{"namespace":"lab-coder-pilot","service_port":18443},"users":[]}`
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	state, err := (FileSource{Path: path}).Load(context.Background())
	if err != nil {
		t.Fatalf("load: %v", err)
	}
	if state.Provisioner.ServiceAccount != "coder" {
		t.Fatalf("provisioner = %+v", state.Provisioner)
	}
	if !strings.HasPrefix((FileSource{Path: path}).Name(), "file:") {
		t.Fatal("source name should identify the file")
	}
}
