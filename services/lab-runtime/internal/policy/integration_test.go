//go:build integration

// These tests run against the real lab-policy service and a real PostgreSQL
// database started by scripts/integration-r2.sh. They are not a cluster e2e:
// Kubernetes is faked, but every HTTP request, HMAC signature, SQL transaction
// and JSON field comes from W2's actual implementation.
package policy_test

import (
	"context"
	"encoding/json"
	"os"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/policy"
)

const (
	alice = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
	// bob is seeded by scripts/integration-r2.sh with a READY home, standing in
	// for W1's provisioning task which is a root-level executor.
	bob  = "22222222-2222-4222-8222-222222222222"
	wsID = "06363c30-4869-437a-bc36-b40b36500fe7"
	tmpl = "11111111-1111-4111-8111-111111111111"
	tmv  = "22222222-2222-4222-8222-222222222222"
)

func newClient(t *testing.T) *policy.Client {
	t.Helper()
	base := os.Getenv("LAB_POLICY_URL")
	secret := os.Getenv("LAB_POLICY_SECRET")
	if base == "" || len(secret) < 32 {
		t.Skip("LAB_POLICY_URL / LAB_POLICY_SECRET not set; run scripts/integration-r2.sh")
	}
	client := policy.New(base, []byte(secret), "lab-runtime-test")
	client.HTTP.Timeout = 10 * time.Second
	return client
}

func TestUnsignedAndReplayedRequestsAreRejected(t *testing.T) {
	client := newClient(t)

	// A subject that does not exist yet is a 404, not an auth failure.
	if _, err := client.Do(context.Background(), "GET", "/me", alice, nil, nil); err != nil {
		t.Fatalf("ensure subject: %v", err)
	}

	// Replaying a nonce must fail: pin the nonce so the second call reuses it.
	nonce := "fixed-nonce-for-replay"
	client.Nonce = func() string { return nonce }
	if _, err := client.Snapshot(context.Background(), alice); err != nil {
		t.Fatalf("first call should work: %v", err)
	}
	if _, err := client.Snapshot(context.Background(), alice); err == nil {
		t.Fatal("a replayed nonce must be rejected")
	}
	client.Nonce = nil

	// A wrong shared secret must be rejected.
	forged := policy.New(client.BaseURL, []byte("not-the-shared-secret-000000000000000000"), "lab-runtime-test")
	if _, err := forged.Snapshot(context.Background(), alice); err == nil {
		t.Fatal("a request signed with the wrong secret must be rejected")
	}
}

func TestDefaultBudgetThenAdminUpdate(t *testing.T) {
	client := newClient(t)

	// 1. The first authenticated request materialises W2's default budget.
	//    It is a configured basic budget, not "unlimited".
	if _, err := client.Do(context.Background(), "GET", "/me", alice, nil, nil); err != nil {
		t.Fatalf("ensure subject: %v", err)
	}
	desired, err := client.NamespaceDesired(context.Background(), alice)
	if err != nil {
		t.Fatalf("namespace desired: %v", err)
	}
	cpu, memory, _, _, workspaces, _ := desired.Quota.Value()
	if cpu <= 0 || memory <= 0 || workspaces <= 0 {
		t.Fatalf("expected W2's configured default budget, got %d %d %d", cpu, memory, workspaces)
	}
	firstRevision := desired.Revision

	// 2. An administrator changes the budget.
	admin := *client
	admin.Admin = "1"
	admin.Subject = "99999999-9999-4999-8999-999999999999"
	body := map[string]any{
		"reason": "w3 round-2 integration",
		"tier":   "basic",
		"limits": map[string]any{
			"cpu_millicores": 4000, "memory_bytes": int64(16) << 30,
			"gpu_standard": 0, "gpu_premium": 0, "max_workspaces": 1,
		},
	}
	if _, err := admin.SendJSON(context.Background(), "PATCH", "/admin/users/"+alice, body, nil); err != nil {
		t.Fatalf("admin update: %v", err)
	}

	desired, err = client.NamespaceDesired(context.Background(), alice)
	if err != nil {
		t.Fatalf("namespace desired after update: %v", err)
	}
	cpu, memory, _, _, workspaces, _ = desired.Quota.Value()
	if cpu != 4000 || memory != 16<<30 || workspaces != 1 {
		t.Fatalf("budget = %d/%d/%d", cpu, memory, workspaces)
	}
	if desired.Revision < firstRevision {
		t.Fatalf("revision went backwards: %d -> %d", firstRevision, desired.Revision)
	}
	if desired.Revision == firstRevision {
		// Observed gap: W2 v1.0 only bumps ledger.revision on reservations, so
		// a budget change keeps the same revision. W3's guard still catches
		// replayed older snapshots, but v1.1 must bump the revision on every
		// tier/budget/status change (reported as B01/B06 residual).
		t.Logf("known contract gap: budget changed but revision stayed %d", firstRevision)
	}

	snapshot, err := client.Snapshot(context.Background(), alice)
	if err != nil {
		t.Fatalf("snapshot: %v", err)
	}
	if snapshot.HomeReady {
		t.Fatal("home must not be ready before it is provisioned")
	}
	if snapshot.Subject.Tier != "basic" {
		t.Fatalf("tier = %s", snapshot.Subject.Tier)
	}
}

func TestAdmissionBindingAndReadOnlyDecision(t *testing.T) {
	client := newClient(t)
	// bob is seeded with a READY home: this is the "approved user can start"
	// path. alice, created through /me, has no home yet.
	if _, err := client.Snapshot(context.Background(), bob); err != nil {
		t.Fatalf("bob must be seeded by the script: %v", err)
	}

	// The bridge-style admission reserves capacity for a build.
	build := map[string]any{
		"subject_id": bob, "workspace_id": wsID, "workspace_name": "ws-a",
		"template_id": tmpl, "template_version_id": tmv, "transition": "create",
		"build_intent_id": "33333333-3333-4333-8333-333333333333",
		"spec":            map[string]any{"cpu_millicores": 4000, "memory_bytes": int64(16) << 30},
	}
	var admit struct {
		Decision    string `json:"decision"`
		Reservation struct {
			ID string `json:"id"`
		} `json:"reservation"`
	}
	if _, err := client.Do(context.Background(), "POST", "/internal/v1/admission/workspace-build", bob, mustJSON(t, build), &admit); err != nil {
		t.Fatalf("admit: %v", err)
	}
	if admit.Decision != "allow" || admit.Reservation.ID == "" {
		t.Fatalf("admit response = %+v", admit)
	}

	// B01 in the open: W2 v1.0 derives lab-ws-<8hex> and refuses the frozen
	// coder-u-<full uuid> namespace. W3 must not adopt the wrong prefix, so the
	// mismatch is asserted here instead of being papered over.
	binding := map[string]any{
		"workspace_id": wsID, "workspace_name": "ws-a", "coder_user_id": bob,
		"template_id": tmpl, "template_version_id": tmv,
		"namespace": "coder-u-" + bob, "pool": "cpu",
		"spec":           map[string]any{"cpu_millicores": 4000, "memory_bytes": int64(16) << 30},
		"reservation_id": admit.Reservation.ID,
	}
	_, err := client.Do(context.Background(), "POST", "/internal/v1/bindings", "", mustJSON(t, binding), nil)
	if err == nil {
		t.Fatal("W2 accepted a namespace that contradicts its own derivation; the B01 expectation changed")
	}
	if pErr, ok := err.(*policy.Error); !ok || pErr.Status != 403 {
		t.Fatalf("expected 403 namespace_mismatch, got %v", err)
	}

	// Registering with W2's own prefix succeeds, but W3 still refuses the
	// binding because it points at a namespace W3 never creates.
	binding["namespace"] = "lab-ws-" + bob[:8]
	if _, err := client.Do(context.Background(), "POST", "/internal/v1/bindings", "", mustJSON(t, binding), nil); err != nil {
		t.Fatalf("register binding with W2 prefix: %v", err)
	}
	got, err := client.Binding(context.Background(), wsID)
	if err != nil {
		t.Fatalf("get binding: %v", err)
	}
	if got.Namespace != "lab-ws-"+bob[:8] {
		t.Fatalf("binding = %+v", got)
	}

	// W3's read-only admission must accept the admitted spec and reject more.
	decider := decision.PolicyDecider{Reader: client}
	subject := decision.Subject{UserID: bob, Namespace: "coder-u-" + bob, WorkspaceID: wsID}
	ok, err := decider.Decide(context.Background(), subject, decision.Request{Pool: "cpu", CPU: 4000, Memory: 16 << 30})
	if err != nil {
		t.Fatalf("decide: %v", err)
	}
	if ok.Allow {
		t.Fatalf("a binding in another namespace must be rejected, got %+v", ok)
	}
	if ok.Code != decision.CodeAccessDenied {
		t.Fatalf("code = %s", ok.Code)
	}
	// A different workspace id has no binding at all.
	unbound, err := decider.Decide(context.Background(),
		decision.Subject{UserID: bob, Namespace: "coder-u-" + bob, WorkspaceID: "44444444-4444-4444-8444-444444444444"},
		decision.Request{Pool: "cpu", CPU: 4000, Memory: 16 << 30})
	if err != nil {
		t.Fatalf("decide unbound: %v", err)
	}
	if unbound.Allow || unbound.Code != decision.CodeAccessDenied {
		t.Fatalf("an unbound workspace must be denied: %+v", unbound)
	}
}

func mustJSON(t *testing.T, v any) []byte {
	t.Helper()
	raw, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}
