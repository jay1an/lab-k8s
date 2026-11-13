package decision

import (
	"context"
	"net/http"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

const (
	user      = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
	workspace = "06363c30-4869-437a-bc36-b40b36500fe7"
	namespace = "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
)

type fakeReader struct {
	binding  policy.WorkspaceBinding
	bindingR *policy.Error
	snapshot policy.PolicySnapshot
	snapR    *policy.Error
	snaps    int
}

func (f *fakeReader) Snapshot(context.Context, string) (policy.PolicySnapshot, error) {
	f.snaps++
	if f.snapR != nil {
		return f.snapshot, f.snapR
	}
	return f.snapshot, nil
}

func (f *fakeReader) Binding(context.Context, string) (policy.WorkspaceBinding, error) {
	if f.bindingR != nil {
		return f.binding, f.bindingR
	}
	return f.binding, nil
}

func baseReader() *fakeReader {
	cpu := int64(4000)
	memory := int64(16 << 30)
	gpu := 0
	return &fakeReader{
		binding: policy.WorkspaceBinding{
			WorkspaceID: workspace, CoderUserID: user, Namespace: namespace, Pool: "cpu",
			Spec: policy.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30},
		},
		snapshot: policy.PolicySnapshot{
			Limits:       policy.Budget{CPUMillicores: &cpu, MemoryBytes: &memory, GPUStandard: &gpu, GPUPremium: &gpu},
			HomeReady:    true,
			PoolsAllowed: []string{"cpu"},
			Revision:     5,
		},
	}
}

func subject() Subject { return Subject{UserID: user, Namespace: namespace, WorkspaceID: workspace} }

func request() Request {
	return Request{UID: "u1", Operation: "CREATE", Kind: "Deployment", Name: "ws",
		Pool: "cpu", CPU: 4000, Memory: 16 << 30}
}

func TestAllowsWithinBindingAndAllowance(t *testing.T) {
	reader := baseReader()
	decider := PolicyDecider{Reader: reader, Now: func() time.Time { return time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC) }}
	d, err := decider.Decide(context.Background(), subject(), request())
	if err != nil {
		t.Fatalf("decide: %v", err)
	}
	if !d.Allow {
		t.Fatalf("expected allow, got %+v", d)
	}
	if len(d.Constraints.VolumeClaims) != 3 || d.Constraints.VolumeClaims[0] != "home-585608cacffb4ccda426cec3c4d5dd6e" {
		t.Fatalf("volume claims = %v", d.Constraints.VolumeClaims)
	}
}

func TestRepeatedAdmissionsShareOneAuthorisation(t *testing.T) {
	// A Deployment, its ReplicaSet and its Pod are three admissions for the same
	// workspace. They must all be allowed without consuming anything.
	reader := baseReader()
	decider := PolicyDecider{Reader: reader}
	for _, kind := range []string{"Deployment", "ReplicaSet", "Pod"} {
		req := request()
		req.Kind = kind
		d, err := decider.Decide(context.Background(), subject(), req)
		if err != nil {
			t.Fatalf("%s: %v", kind, err)
		}
		if !d.Allow {
			t.Fatalf("%s must be allowed, got %+v", kind, d)
		}
	}
	if reader.snaps != 3 {
		t.Fatalf("snapshots read = %d", reader.snaps)
	}
}

func TestRunningSpecMayNotExceedBinding(t *testing.T) {
	reader := baseReader()
	decider := PolicyDecider{Reader: reader}
	req := request()
	req.CPU = 8000
	d, _ := decider.Decide(context.Background(), subject(), req)
	if d.Allow {
		t.Fatal("a pod larger than the admitted spec must be rejected")
	}
	if d.Code != CodeQuotaExceeded {
		t.Fatalf("code = %s", d.Code)
	}
}

func TestForeignBindingIsRejected(t *testing.T) {
	reader := baseReader()
	reader.binding.CoderUserID = "00000000-0000-0000-0000-000000000001"
	d, _ := PolicyDecider{Reader: reader}.Decide(context.Background(), subject(), request())
	if d.Allow || d.Code != CodeAccessDenied {
		t.Fatalf("decision = %+v", d)
	}

	reader = baseReader()
	reader.binding.Namespace = "coder-u-00000000-0000-0000-0000-000000000001"
	d, _ = PolicyDecider{Reader: reader}.Decide(context.Background(), subject(), request())
	if d.Allow {
		t.Fatal("a binding for another namespace must be rejected")
	}
}

func TestUnknownWorkspaceIsRejected(t *testing.T) {
	reader := baseReader()
	reader.bindingR = &policy.Error{Status: http.StatusNotFound, Body: `{"code":"NOT_FOUND"}`}
	d, err := PolicyDecider{Reader: reader}.Decide(context.Background(), subject(), request())
	if err != nil {
		t.Fatalf("decide: %v", err)
	}
	if d.Allow || d.Code != CodeAccessDenied {
		t.Fatalf("decision = %+v", d)
	}
}

func TestHomeNotReadyIsRejected(t *testing.T) {
	reader := baseReader()
	reader.snapshot.HomeReady = false
	d, _ := PolicyDecider{Reader: reader}.Decide(context.Background(), subject(), request())
	if d.Allow || d.Code != CodeHomeNotReady {
		t.Fatalf("decision = %+v", d)
	}
}

func TestGrantRaisesTheCeilingButNotTheBinding(t *testing.T) {
	reader := baseReader()
	gpu := 1
	reader.binding.Spec.GPUStandard = 1
	reader.binding.Pool = "gpu-standard"
	now := time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC)
	reader.snapshot.PoolsAllowed = []string{"cpu", "gpu-standard"}
	reader.snapshot.EffectiveGrants = []policy.Grant{{
		Pool: "gpu-standard", MaxSpec: policy.Spec{CPUMillicores: 4000, MemoryBytes: 16 << 30, GPUStandard: 1},
		ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour),
	}}
	_ = gpu
	decider := PolicyDecider{Reader: reader, Now: func() time.Time { return now }}
	req := request()
	req.Pool = "gpu-standard"
	req.GPU = 1
	d, err := decider.Decide(context.Background(), subject(), req)
	if err != nil {
		t.Fatalf("decide: %v", err)
	}
	if !d.Allow {
		t.Fatalf("an active grant must let the workspace keep its admitted GPU: %+v", d)
	}

	// The binding still bounds the admitted spec.
	req.GPU = 2
	if d, _ := decider.Decide(context.Background(), subject(), req); d.Allow {
		t.Fatal("a pod may not exceed the admitted GPU count even with a grant")
	}
}

func TestPoolMismatchIsRejected(t *testing.T) {
	reader := baseReader()
	req := request()
	req.Pool = "gpu-premium"
	d, _ := PolicyDecider{Reader: reader}.Decide(context.Background(), subject(), req)
	if d.Allow {
		t.Fatal("a different pool than the binding must be rejected")
	}
}
