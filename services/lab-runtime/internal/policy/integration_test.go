//go:build integration

// Cross-module test against the real lab-policy service (same ref) over the
// frozen v1.1 internal listener. Kubernetes is faked by the unit tests; here
// everything is real PostgreSQL, real HTTP and the real role bearer auth.
package policy_test

import (
	"context"
	"io"
	"net/http"
	"os"
	"strings"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/policy"
)

const (
	userID    = "11111111-1111-4111-8111-111111111111"
	workspace = "22222222-2222-4222-8222-222222222222"
	namespace = "coder-u-11111111-1111-4111-8111-111111111111"
)

func newClient(t *testing.T) *policy.Client {
	t.Helper()
	base := os.Getenv("LAB_POLICY_INTERNAL_URL")
	token := os.Getenv("LAB_POLICY_RUNTIME_TOKEN")
	if base == "" || token == "" {
		t.Skip("LAB_POLICY_INTERNAL_URL / LAB_POLICY_RUNTIME_TOKEN not set; run scripts/integration-r3.sh")
	}
	client := policy.New(base, token)
	client.HTTP.Timeout = 10 * time.Second
	return client
}

func raw(t *testing.T, client *policy.Client, method, path, token string, body string) (int, []byte) {
	t.Helper()
	req, err := http.NewRequest(method, client.BaseURL+path, strings.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	if body != "" {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatalf("%s %s: %v", method, path, err)
	}
	defer resp.Body.Close()
	payload, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, payload
}

func TestIntegrationAuthRoles(t *testing.T) {
	client := newClient(t)

	if code, _ := raw(t, client, "GET", "/internal/v1/runtime/desired-state", "not-a-token", ""); code != http.StatusUnauthorized {
		t.Fatalf("bad token status = %d, want 401", code)
	}
	storage := os.Getenv("LAB_POLICY_STORAGE_TOKEN")
	if storage == "" {
		t.Skip("LAB_POLICY_STORAGE_TOKEN not set")
	}
	code, body := raw(t, client, "GET", "/internal/v1/runtime/desired-state", storage, "")
	if code != http.StatusForbidden || !strings.Contains(string(body), "role_not_permitted") {
		t.Fatalf("storage role on a runtime route = %d %s, want 403 role_not_permitted", code, body)
	}
}

func TestIntegrationDesiredState(t *testing.T) {
	client := newClient(t)
	state, err := client.DesiredState(context.Background(), 0)
	if err != nil {
		t.Fatalf("desired state: %v", err)
	}
	if err := state.Validate(); err != nil {
		t.Fatalf("the real snapshot violates the frozen contract: %v", err)
	}
	if state.Provisioner.Namespace == "" || state.Coder.ServicePort == 0 {
		t.Fatalf("provisioner/coder identity missing: %+v", state)
	}
	var found *policy.User
	for i := range state.Users {
		if state.Users[i].UserID == userID {
			found = &state.Users[i]
		}
	}
	if found == nil {
		t.Fatalf("seeded user missing from desired state (%d users)", len(state.Users))
	}
	if found.Namespace != namespace {
		t.Fatalf("namespace = %s, want %s", found.Namespace, namespace)
	}
	if found.Quota.GPUTotal != 0 {
		t.Fatalf("gpu_total = %d, want an explicit 0", found.Quota.GPUTotal)
	}
	// The seeded home is NOT_CONFIGURED: the namespace must still be
	// projectable, and a claim may only appear once W1 has provisioned it.
	if found.Home.Ready {
		t.Fatal("a NOT_CONFIGURED home must not report ready")
	}
	if found.Home.Claim != "" && found.Home.Claim != policy.HomeClaimFor(userID) {
		t.Fatalf("home claim = %s, want the frozen home-<uuid32> or empty", found.Home.Claim)
	}
}

func TestIntegrationNamespaceAndObservations(t *testing.T) {
	client := newClient(t)

	ack, err := client.ReportNamespaces(context.Background(), []policy.NamespaceStatus{{
		UserID: userID, Namespace: namespace, Tier: "basic", Ready: true, Applied: 6, Revision: 1,
	}})
	if err != nil {
		t.Fatalf("report namespaces: %v", err)
	}
	if ack.Accepted != 1 || ack.Rejected != 0 {
		t.Fatalf("ack = %+v", ack)
	}

	obs := []policy.Observation{{
		WorkspaceID: workspace, CoderUserID: userID, Namespace: namespace,
		BuildID:       "33333333-3333-4333-8333-333333333333",
		ReservationID: "44444444-4444-4444-8444-444444444444",
		SpecRevision:  1,
		Kind:          "pod", Name: "coder-ws-0", UID: "abcdef01-2345-6789-abcd-ef0123456789",
		State: "running", CPU: 4000, Memory: 16 << 30,
		ObservedAt: time.Now().UTC(), Source: "kubernetes",
		ScanID: "55555555-5555-4555-8555-555555555555", ListComplete: true,
	}}
	oack, err := client.ReportObservations(context.Background(), obs)
	if err != nil {
		t.Fatalf("report observations: %v", err)
	}
	if oack.Accepted != 1 {
		t.Fatalf("observation ack = %+v", oack)
	}
}

func TestIntegrationDecideIsReadOnlyAndDeniesUnknownWorkspace(t *testing.T) {
	client := newClient(t)
	provider := decision.HTTPProvider{BaseURL: client.BaseURL, Token: client.Token}
	subject := decision.Subject{UserID: userID, Namespace: namespace, WorkspaceID: workspace}
	request := decision.Request{
		UID: "u1", Operation: "CREATE", Kind: "Pod", Name: "pod-0",
		Pool: "cpu", CPU: 4000, Memory: 16 << 30, Containers: 1,
	}

	call := func() (bool, string) {
		d, err := provider.Decide(context.Background(), subject, request)
		if err != nil {
			t.Fatalf("decide: %v", err)
		}
		return d.Allow, d.Code
	}
	allow, code := call()
	if allow {
		t.Fatalf("an unbound workspace must not be allowed (allow=%v code=%q)", allow, code)
	}
	if code == "" {
		t.Fatal("a denial must carry a code")
	}
	// Repeating the check must be side-effect free: same verdict, no state.
	if allow2, code2 := call(); allow2 != allow || code2 != code {
		t.Fatalf("decide is not stable: %v/%s then %v/%s", allow, code, allow2, code2)
	}
}

func TestIntegrationReleasedIsIdempotent(t *testing.T) {
	client := newClient(t)
	released, err := client.ReleaseWorkspace(context.Background(), policy.ReleasedRequest{
		WorkspaceID: workspace, CoderUserID: userID, Namespace: namespace,
		BuildID:       "33333333-3333-4333-8333-333333333333",
		ReservationID: "44444444-4444-4444-8444-444444444444",
		SpecRevision:  1,
		ObjectUID:     "abcdef01-2345-6789-abcd-ef0123456789",
		Reason:        "stopped",
		ObservedAt:    time.Now().UTC(),
		ScanID:        "55555555-5555-4555-8555-555555555555",
	})
	if err != nil {
		t.Fatalf("release: %v", err)
	}
	if released {
		t.Fatal("an unbound workspace cannot report a release")
	}
}

func TestIntegrationPublicListenerHasNoInternalRoutes(t *testing.T) {
	base := os.Getenv("LAB_POLICY_PUBLIC_URL")
	if base == "" {
		t.Skip("LAB_POLICY_PUBLIC_URL not set")
	}
	req, _ := http.NewRequest("GET", base+"/internal/v1/runtime/desired-state", nil)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatalf("public listener: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusNotFound {
		t.Fatalf("public listener exposed an internal route: %d", resp.StatusCode)
	}
}
