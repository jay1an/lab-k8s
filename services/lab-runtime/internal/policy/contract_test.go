package policy

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

// The canonical string is the contract with W2's internal/auth.Canonical. This
// test rebuilds it by hand so a refactor cannot silently change the format.
func TestCanonicalFormat(t *testing.T) {
	body := []byte(`{"a":1}`)
	sum := sha256.Sum256(body)
	want := strings.Join([]string{
		"POST",
		"/api/v2/lab/platform/internal/v1/usage",
		"2026-11-13T12:00:00Z",
		"nonce-1",
		"585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
		"lab-runtime",
		"0",
		hex.EncodeToString(sum[:]),
	}, "\n")
	if got := Canonical("post", "/api/v2/lab/platform/internal/v1/usage", "2026-11-13T12:00:00Z", "nonce-1", "585608ca-cffb-4ccd-a426-cec3c4d5dd6e", "lab-runtime", "0", body); got != want {
		t.Fatalf("canonical string mismatch:\n got %q\nwant %q", got, want)
	}
}

// verify mirrors W2's server side so the test proves both ends agree.
func verify(secret []byte, r *http.Request, body []byte) error {
	canonical := Canonical(r.Method, r.URL.Path, r.Header.Get("X-Lab-Timestamp"), r.Header.Get("X-Lab-Nonce"),
		r.Header.Get("X-Lab-Subject"), r.Header.Get("X-Lab-Service"), r.Header.Get("X-Lab-Admin"), body)
	mac := hmac.New(sha256.New, secret)
	mac.Write([]byte(canonical))
	want := hex.EncodeToString(mac.Sum(nil))
	if !hmac.Equal([]byte(want), []byte(r.Header.Get("X-Lab-Signature"))) {
		return errString("signature mismatch")
	}
	return nil
}

type errString string

func (e errString) Error() string { return string(e) }

func TestClientSignsRequestsThatW2WouldAccept(t *testing.T) {
	secret := []byte("0123456789012345678901234567890123456789")
	var seenPath, seenSubject string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		if err := verify(secret, r, body); err != nil {
			http.Error(w, err.Error(), http.StatusForbidden)
			return
		}
		seenPath = r.URL.Path
		seenSubject = r.Header.Get("X-Lab-Subject")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"home_ready":true,"revision":7,"limits":{"cpu_millicores":8000}}`))
	}))
	defer server.Close()

	client := New(server.URL, secret, "lab-runtime")
	snapshot, err := client.Snapshot(context.Background(), "585608ca-cffb-4ccd-a426-cec3c4d5dd6e")
	if err != nil {
		t.Fatalf("snapshot: %v", err)
	}
	if !snapshot.HomeReady || snapshot.Revision != 7 {
		t.Fatalf("snapshot = %+v", snapshot)
	}
	if seenPath != "/api/v2/lab/platform/internal/v1/snapshot/585608ca-cffb-4ccd-a426-cec3c4d5dd6e" {
		t.Fatalf("path = %s", seenPath)
	}
	if seenSubject != "585608ca-cffb-4ccd-a426-cec3c4d5dd6e" {
		t.Fatalf("subject = %s", seenSubject)
	}
}

func TestClientRejectsTamperedServerResponse(t *testing.T) {
	secret := []byte("0123456789012345678901234567890123456789")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusForbidden)
		_, _ = w.Write([]byte(`{"code":"ACCESS_DENIED","message":"nope"}`))
	}))
	defer server.Close()
	client := New(server.URL, secret, "lab-runtime")
	_, err := client.Snapshot(context.Background(), "585608ca-cffb-4ccd-a426-cec3c4d5dd6e")
	var pErr *Error
	if err == nil || !asError(err, &pErr) || pErr.Status != http.StatusForbidden {
		t.Fatalf("expected a typed 403 error, got %v", err)
	}
}

func asError(err error, target **Error) bool {
	typed, ok := err.(*Error)
	if ok {
		*target = typed
	}
	return ok
}

func TestBudgetNilMeansZeroNotUnlimited(t *testing.T) {
	budget := Budget{}
	cpu, memory, gpuStandard, gpuPremium, workspaces, scratch := budget.Value()
	if cpu != 0 || memory != 0 || gpuStandard != 0 || gpuPremium != 0 || workspaces != 0 || scratch != 0 {
		t.Fatalf("nil budget must resolve to zero, got %d %d %d %d %d %d", cpu, memory, gpuStandard, gpuPremium, workspaces, scratch)
	}
}

func TestAllowanceAddsActiveGrantOnly(t *testing.T) {
	now := time.Date(2026, 11, 13, 12, 0, 0, 0, time.UTC)
	cpu := int64(4000)
	zero := 0
	snapshot := PolicySnapshot{
		Limits: Budget{CPUMillicores: &cpu, GPUStandard: &zero, GPUPremium: &zero},
		EffectiveGrants: []Grant{
			{Pool: "gpu-standard", MaxSpec: Spec{CPUMillicores: 8000, MemoryBytes: 32 << 30, GPUStandard: 1},
				ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour)},
			{Pool: "gpu-standard", MaxSpec: Spec{CPUMillicores: 99999},
				ValidFrom: now.Add(-2 * time.Hour), ValidUntil: now.Add(-time.Hour)}, // expired
			{Pool: "gpu-premium", MaxSpec: Spec{CPUMillicores: 99999},
				ValidFrom: now.Add(-time.Hour), ValidUntil: now.Add(time.Hour)}, // wrong pool
		},
	}
	allowance := snapshot.Allowance("gpu-standard", now)
	if allowance.CPUMillicores != 12000 || allowance.GPUStandard != 1 {
		t.Fatalf("allowance = %+v", allowance)
	}
	revoked := now.Add(-time.Minute)
	snapshot.EffectiveGrants[0].RevokedAt = &revoked
	if got := snapshot.Allowance("gpu-standard", now); got.CPUMillicores != 4000 || got.GPUStandard != 0 {
		t.Fatalf("a revoked grant must not raise the ceiling: %+v", got)
	}
}

func TestSnapshotDecodesW2FieldNames(t *testing.T) {
	raw := `{
      "subject": {"coder_user_id": "585608ca-cffb-4ccd-a426-cec3c4d5dd6e", "username": "alice", "tier": "basic", "status": "active"},
      "limits": {"cpu_millicores": 8000, "memory_bytes": 34359738368, "gpu_standard": 0, "gpu_premium": 0, "max_workspaces": 2, "scratch_bytes": 0, "home_bytes": 0},
      "usage": {"cpu_millicores": 1000, "memory_bytes": 1073741824, "workspaces": 1},
      "reserved": {"cpu_millicores": 0, "memory_bytes": 0},
      "effective_grants": [{"id": "11111111-1111-4111-8111-111111111111", "pool": "gpu-standard", "max_spec": {"cpu_millicores": 8000, "memory_bytes": 34359738368, "gpu_standard": 1, "gpu_premium": 0},
        "valid_from": "2026-11-13T00:00:00Z", "valid_until": "2026-11-14T00:00:00Z"}],
      "home_ready": false,
      "pools_allowed": ["cpu"],
      "revision": 12,
      "observed_at": "2026-11-13T12:00:00Z"
    }`
	snapshot := PolicySnapshot{}
	if err := json.Unmarshal([]byte(raw), &snapshot); err != nil {
		t.Fatalf("decode: %v", err)
	}
	if snapshot.Subject.Username != "alice" || snapshot.Revision != 12 || snapshot.HomeReady {
		t.Fatalf("snapshot = %+v", snapshot)
	}
	if snapshot.Limits.MaxWorkspaces == nil || *snapshot.Limits.MaxWorkspaces != 2 {
		t.Fatalf("max_workspaces = %v", snapshot.Limits.MaxWorkspaces)
	}
	if len(snapshot.EffectiveGrants) != 1 || snapshot.EffectiveGrants[0].MaxSpec.GPUStandard != 1 {
		t.Fatalf("grants = %+v", snapshot.EffectiveGrants)
	}
}

func TestNamespaceDesiredDecodesW2Shape(t *testing.T) {
	raw := `{"coder_user_id":"585608ca-cffb-4ccd-a426-cec3c4d5dd6e","namespace":"lab-ws-585608ca","revision":3,
      "quota":{"cpu_millicores":null,"memory_bytes":null,"gpu_standard":null,"gpu_premium":null,"max_workspaces":null,"scratch_bytes":null,"home_bytes":null},
      "labels":{"lab.example/user-id":"585608ca-cffb-4ccd-a426-cec3c4d5dd6e"}}`
	desired := NamespaceDesired{}
	if err := json.Unmarshal([]byte(raw), &desired); err != nil {
		t.Fatalf("decode: %v", err)
	}
	cpu, _, _, _, workspaces, _ := desired.Quota.Value()
	if cpu != 0 || workspaces != 0 {
		t.Fatalf("null quota must decode as zero: %d %d", cpu, workspaces)
	}
	if desired.Namespace != "lab-ws-585608ca" {
		t.Fatalf("namespace = %s", desired.Namespace)
	}
}
