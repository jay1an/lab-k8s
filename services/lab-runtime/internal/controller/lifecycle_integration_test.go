//go:build integration

package controller

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/admission"
	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Run only through services/lab-storage/scripts/w2-integration.sh with
// LAB_REVIEW_RUNTIME=1. Policy/helper/runner/PostgreSQL are real; the Coder API,
// Kubernetes API and kernel quota are explicit test doubles. No cluster access.
func TestIntegratedLabLifecycle(t *testing.T) {
	root := os.Getenv("LAB_REVIEW_ROOT")
	if root == "" {
		t.Skip("run the coordinator cross-service harness")
	}
	if !strings.HasPrefix(os.Getenv("PG_DB"), "labpolicy_w1r4_") {
		t.Fatal("requires harness-owned test database")
	}
	ctx := context.Background()
	owner := os.Getenv("LAB_REVIEW_OWNER_ID")
	namespace := "coder-u-" + owner
	public, internal := os.Getenv("LAB_POLICY_PUBLIC_URL"), os.Getenv("LAB_POLICY_INTERNAL_URL")
	sql := func(query string) string {
		t.Helper()
		cmd := exec.Command(filepath.Join(os.Getenv("PG_BIN"), "psql"), "-h", "127.0.0.1", "-p", os.Getenv("PG_PORT"), "-U", "labpolicy", "-d", os.Getenv("PG_DB"), "-tAc", query)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("test DB assertion: %v %s", err, out)
		}
		return strings.TrimSpace(string(out))
	}
	call := func(token, csrf, method, path string, body any) (int, map[string]any) {
		t.Helper()
		raw, _ := json.Marshal(body)
		req, _ := http.NewRequest(method, public+path, bytes.NewReader(raw))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Cookie", "coder_session_token="+token)
		if method != "GET" {
			req.Header.Set("Origin", "https://lab.example")
			req.Header.Set("X-Lab-CSRF", csrf)
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var out map[string]any
		if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
			t.Fatal(err)
		}
		return resp.StatusCode, out
	}
	status, me := call("user2-session", "", "GET", "/me", nil)
	if status != 200 {
		t.Fatalf("member: %d %+v", status, me)
	}
	memberCSRF := me["csrf_token"].(string)
	status, admin := call("admin-session", "", "GET", "/me", nil)
	if status != 200 {
		t.Fatalf("admin: %d %+v", status, admin)
	}
	adminCSRF := admin["csrf_token"].(string)

	// This API double persists SSA objects, including the controller ConfigMap.
	var mu sync.Mutex
	objects := map[string]map[string]any{}
	var pods []map[string]any
	failList := false
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if r.Method == "GET" && r.URL.Path == "/api/v1/pods" {
			if failList {
				http.Error(w, "injected LIST failure", 503)
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"items": pods})
			return
		}
		if r.Method == "PATCH" {
			var obj map[string]any
			if err := json.NewDecoder(r.Body).Decode(&obj); err != nil {
				http.Error(w, err.Error(), 400)
				return
			}
			objects[r.URL.Path] = obj
			_ = json.NewEncoder(w).Encode(obj)
			return
		}
		if obj, ok := objects[r.URL.Path]; ok {
			_ = json.NewEncoder(w).Encode(obj)
			return
		}
		http.NotFound(w, r)
	}))
	defer api.Close()
	client, err := kube.New(api.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	store := ConfigMapStore{Client: client, Namespace: "lab-runtime-system", Name: "review-state"}
	newCtrl := func() *Controller {
		return &Controller{Client: client, Policy: policy.New(internal, os.Getenv("LAB_POLICY_RUNTIME_TOKEN")), Store: store}
	}
	ctrl := newCtrl()
	reconcile := func() {
		t.Helper()
		if _, err := ctrl.Reconcile(ctx); err != nil {
			t.Fatal(err)
		}
	}
	reconcile()
	if sql("SELECT ready FROM namespace_status WHERE coder_user_id='"+owner+"'") != "t" {
		t.Fatal("controller did not report NamespaceReady")
	}
	status, body := call("admin-session", adminCSRF, "POST", "/admin/users/"+owner+"/home", map[string]any{"requested_bytes": 32 << 20})
	if status != 202 {
		t.Fatalf("queue Home: %d %+v", status, body)
	}
	runner := exec.Command("python3", filepath.Join(root, "scripts/review/run-storage-fixture.py"))
	if out, err := runner.CombinedOutput(); err != nil {
		t.Fatalf("real storage runner: %v %s", err, out)
	}
	status, body = call("user2-session", "", "GET", "/me/home", nil)
	if status != 200 || body["status"] != "READY" {
		t.Fatalf("public Home Ready: %d %+v", status, body)
	}
	identity := body["backend"].(map[string]any)
	if identity["uid"] == nil || identity["gid"] == nil {
		t.Fatal("Home has no trusted POSIX identity")
	}
	t.Log("NamespaceReady -> public Home request -> real runner -> public Home READY")

	for _, scenario := range []struct {
		name, ws, build string
		gpu, pending    bool
	}{
		{"cpu-running", "99999999-9999-4999-8999-999999999999", "b1111111-1111-4111-8111-111111111111", false, false},
		{"cpu-pending-stop", "a1111111-1111-4111-8111-111111111111", "b2222222-2222-4222-8222-222222222222", false, true},
		{"approved-gpu", "a2222222-2222-4222-8222-222222222222", "b3333333-3333-4333-8333-333333333333", true, false},
		{"cpu-restart", "99999999-9999-4999-8999-999999999999", "b4444444-4444-4444-8444-444444444444", false, false},
	} {
		t.Run(scenario.name, func(t *testing.T) {
			template := "00000000-0000-0000-0000-000000000001"
			if scenario.gpu {
				template = "00000000-0000-0000-0000-000000000002"
				code, request := call("user2-session", memberCSRF, "POST", "/requests", map[string]any{"pool": "gpu-standard", "spec": map[string]any{"cpu_millicores": 1000, "memory_bytes": 1 << 30, "gpu_standard": 1}, "duration_seconds": 3600, "reason": "integrated GPU test"})
				if code != 201 {
					t.Fatalf("request: %d %+v", code, request)
				}
				now := time.Now().UTC()
				code, approved := call("admin-session", adminCSRF, "POST", "/admin/requests/"+request["id"].(string)+"/approve", map[string]any{"valid_from": now.Add(-time.Minute).Format(time.RFC3339), "valid_until": now.Add(30 * time.Minute).Format(time.RFC3339), "reason": "integrated approval"})
				if code != 200 {
					t.Fatalf("approve: %d %+v", code, approved)
				}
			}
			helper := exec.Command(os.Getenv("LAB_POLICY_HELPER_BIN"))
			helper.Env = append(os.Environ(), "LAB_POLICY_INTERNAL_URL="+internal, "LAB_POLICY_PROVISIONER_TOKEN=provisioner-token-0000000000000", "CODER_WORKSPACE_ID="+scenario.ws, "CODER_WORKSPACE_BUILD_ID="+scenario.build)
			helper.Stdin = strings.NewReader(fmt.Sprintf(`{"owner_id":%q,"template_id":%q,"transition":"start"}`, owner, template))
			raw, err := helper.Output()
			if err != nil {
				if e, ok := err.(*exec.ExitError); ok {
					t.Fatalf("helper: %s", e.Stderr)
				}
				t.Fatal(err)
			}
			var gate map[string]string
			if err := json.Unmarshal(raw, &gate); err != nil {
				t.Fatal(err)
			}
			for _, key := range []string{"namespace", "home_claim", "home_volume", "uid", "gid", "build_id", "reservation_id", "spec_revision"} {
				if gate[key] == "" || gate[key] == "0" {
					t.Fatalf("incomplete helper %s: %s", key, raw)
				}
			}
			resID := gate["reservation_id"]
			state := func() string { return sql("SELECT state FROM reservations WHERE id='" + resID + "'") }
			if state() != "RESERVED" {
				t.Fatalf("helper did not reserve: %s", state())
			}
			reconcile()
			labels := map[string]any{project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: owner, project.WorkspaceIDLabel: scenario.ws, "lab.example/build-id": gate["build_id"], "lab.example/reservation-id": resID, "lab.example/spec-revision": gate["spec_revision"]}
			requests := map[string]any{"cpu": "1", "memory": "1Gi", "ephemeral-storage": "128Mi"}
			limits := map[string]any{"cpu": "1", "memory": "1Gi", "ephemeral-storage": "1Gi"}
			podSpec := map[string]any{"automountServiceAccountToken": false, "nodeSelector": map[string]any{"lab.example/role": "compute"}, "securityContext": map[string]any{"runAsNonRoot": true, "seccompProfile": map[string]any{"type": "RuntimeDefault"}}, "containers": []any{map[string]any{"name": "dev", "image": "fixture@sha256:0000", "securityContext": map[string]any{"allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true, "runAsNonRoot": true, "capabilities": map[string]any{"drop": []any{"ALL"}}}, "resources": map[string]any{"requests": requests, "limits": limits}}}}
			if scenario.gpu {
				requests["nvidia.com/gpu"], limits["nvidia.com/gpu"] = "1", "1"
				podSpec["nodeSelector"] = map[string]any{"lab.example/role": "compute", "lab.example/pool": "gpu-standard", "lab.example/gpu-model": "Tesla-T4"}
				podSpec["runtimeClassName"] = "nvidia"
			}
			deployment := map[string]any{"apiVersion": "apps/v1", "kind": "Deployment", "metadata": map[string]any{"name": "review", "namespace": namespace}, "spec": map[string]any{"replicas": 1, "strategy": map[string]any{"type": "Recreate"}, "template": map[string]any{"metadata": map[string]any{"labels": labels}, "spec": podSpec}}}
			handler := &admission.Handler{Client: client, Decisions: decision.StrictProvider{Inner: decision.HTTPProvider{BaseURL: internal, Token: os.Getenv("LAB_POLICY_RUNTIME_TOKEN")}}, ProvisionerNamespace: "lab-coder-official", ProvisionerServiceAccount: "coder", Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime"}
			allowed := func() bool {
				t.Helper()
				review := map[string]any{"apiVersion": "admission.k8s.io/v1", "kind": "AdmissionReview", "request": map[string]any{"uid": "review", "kind": map[string]any{"group": "apps", "version": "v1", "kind": "Deployment"}, "namespace": namespace, "operation": "CREATE", "userInfo": map[string]any{"username": "system:serviceaccount:lab-coder-official:coder"}, "object": deployment}}
				b, _ := json.Marshal(review)
				rec := httptest.NewRecorder()
				handler.ServeHTTP(rec, httptest.NewRequest("POST", "/validate", bytes.NewReader(b)))
				var result struct {
					Response struct {
						Allowed bool `json:"allowed"`
					} `json:"response"`
				}
				if err := json.Unmarshal(rec.Body.Bytes(), &result); err != nil {
					t.Fatal(err)
				}
				if !result.Response.Allowed {
					t.Logf("admission: %s", rec.Body.Bytes())
				}
				return result.Response.Allowed
			}
			if !allowed() {
				t.Fatal("legitimate helper-bound workload was rejected")
			}
			labels["lab.example/build-id"] = "deadbeef-dead-4eef-8ead-deadbeefdead"
			if allowed() {
				t.Error("forged build identity was allowed")
			}
			labels["lab.example/build-id"] = gate["build_id"]
			phase := "Running"
			if scenario.pending {
				phase = "Pending"
			}
			pod := map[string]any{"metadata": map[string]any{"name": "pod-" + scenario.name, "namespace": namespace, "uid": "uid-" + scenario.name, "labels": labels}, "spec": podSpec, "status": map[string]any{"phase": phase}}
			mu.Lock()
			pods = []map[string]any{pod}
			mu.Unlock()
			reconcile()
			want := "COMMITTED"
			if scenario.pending {
				want = "RESERVED"
			}
			if state() != want {
				t.Fatalf("observation did not account for %s: %s", phase, state())
			}
			if !allowed() {
				t.Fatal("repeated admission lost current-instance authorization")
			}
			projection, err := ctrl.Policy.DesiredState(ctx, 0)
			if err != nil {
				t.Fatal(err)
			}
			for _, user := range projection.Users {
				if user.UserID == owner {
					if user.Quota.EphemeralStorageByte < int64(user.Quota.Pods)*(128<<20) {
						t.Fatal("system ephemeral storage lost its per-workspace floor")
					}
					if scenario.gpu && user.Quota.GPUStandard < 1 {
						t.Fatal("consumed Grant lost quota projection for its current instance")
					}
				}
			}
			ctrl = newCtrl() // ConfigMap-backed recovery, not shared Go memory.
			mu.Lock()
			failList = true
			mu.Unlock()
			if _, err := ctrl.Reconcile(ctx); err == nil {
				t.Fatal("LIST fault was hidden")
			}
			if state() != want {
				t.Fatal("LIST failure refunded capacity")
			}
			mu.Lock()
			failList = false
			pods = nil
			mu.Unlock()
			reconcile()
			reconcile()
			if state() != "RELEASED" {
				t.Fatalf("stop did not release exact instance: %s", state())
			}
			if left := sql("SELECT used_cpu+reserved_cpu FROM ledger WHERE coder_user_id='" + owner + "'"); left != "0" {
				t.Fatalf("capacity leaked after stop: %s", left)
			}
			t.Log("real helper -> webhook -> Pending/Running -> controller restart/LIST fault -> confirmed stop passed")
		})
	}
}
