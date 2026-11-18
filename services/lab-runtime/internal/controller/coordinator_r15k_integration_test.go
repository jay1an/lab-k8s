//go:build integration

package controller

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Real Runtime controller and Policy binary/HTTP/PostgreSQL; only the Coder
// and Kubernetes protocols are synthetic. No kubeconfig or real accounts.
func TestCoordinatorR15KRealNeverCreatedChain(t *testing.T) {
	bin, sqlTool := os.Getenv("LAB_R15K_POLICY_BIN"), os.Getenv("LAB_R15K_SQL_TOOL")
	if bin == "" || sqlTool == "" {
		t.Skip("run with the owned coordinator integration fixture")
	}
	for _, name := range []string{"deleted_release", "template_deployment_present", "released_then_new_instance", "list_failure", "upstream_retry"} {
		t.Run(name, func(t *testing.T) {
			ctx := context.Background()
			const token = "r15k-runtime-synthetic-00000000001"
			build, reservation := "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
			var mu sync.Mutex
			unavailable := name == "upstream_retry"
			coderAPI := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				mu.Lock()
				defer mu.Unlock()
				w.Header().Set("Content-Type", "application/json")
				if unavailable {
					w.WriteHeader(http.StatusServiceUnavailable)
					return
				}
				if strings.HasPrefix(r.URL.Path, "/api/v2/workspacebuilds/") {
					_ = json.NewEncoder(w).Encode(map[string]any{"id": strings.TrimPrefix(r.URL.Path, "/api/v2/workspacebuilds/"), "workspace_id": testWS,
						"workspace_owner_id": testUser, "status": "failed", "transition": "start", "job": map[string]any{"status": "failed"}})
					return
				}
				if r.URL.Path == "/api/v2/workspaces/"+testWS {
					if name == "deleted_release" && r.URL.Query().Get("include_deleted") != "true" {
						w.WriteHeader(http.StatusGone)
						return
					}
					transition, status := "stop", "stopped"
					if name == "deleted_release" {
						transition, status = "delete", "deleted"
					}
					_ = json.NewEncoder(w).Encode(map[string]any{"id": testWS, "owner_id": testUser,
						"latest_build": map[string]any{"id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", "workspace_id": testWS,
							"status": status, "transition": transition, "job": map[string]any{"status": "succeeded"}}})
					return
				}
				http.NotFound(w, r)
			}))
			t.Cleanup(coderAPI.Close)
			port := func() string {
				l, err := net.Listen("tcp", "127.0.0.1:0")
				if err != nil {
					t.Fatal(err)
				}
				a := l.Addr().String()
				_ = l.Close()
				return a
			}
			public, internal := port(), port()
			log, err := os.Create(filepath.Join(t.TempDir(), "policy.log"))
			if err != nil {
				t.Fatal(err)
			}
			cmd := exec.Command(bin)
			for _, e := range os.Environ() {
				if !strings.HasPrefix(e, "LAB_POLICY_") || strings.HasPrefix(e, "LAB_POLICY_TEST_DSN=") {
					cmd.Env = append(cmd.Env, e)
				}
			}
			cmd.Env = append(cmd.Env, "LAB_POLICY_DATABASE_URL="+os.Getenv("LAB_POLICY_TEST_DSN"), "LAB_POLICY_CODER_URL="+coderAPI.URL,
				"LAB_POLICY_CODER_TOKEN=r15k-synthetic-read-token", "LAB_POLICY_RUNTIME_TOKEN="+token,
				"LAB_POLICY_STORAGE_TOKEN=r15k-storage-synthetic-00000000001", "LAB_POLICY_PROVISIONER_TOKEN=r15k-provisioner-synthetic-00000001",
				"LAB_POLICY_CSRF_KEY=r15k-synthetic-key-000000000000000000000", "LAB_POLICY_PUBLIC_LISTEN="+public, "LAB_POLICY_INTERNAL_LISTEN="+internal,
				"LAB_POLICY_CODER_PORT=3000")
			cmd.Stdout, cmd.Stderr = log, log
			if err := cmd.Start(); err != nil {
				t.Fatal(err)
			}
			done := make(chan error, 1)
			go func() { done <- cmd.Wait() }()
			t.Cleanup(func() {
				_ = cmd.Process.Signal(os.Interrupt)
				select {
				case <-done:
				case <-time.After(5 * time.Second):
					_ = cmd.Process.Kill()
					<-done
				}
				_ = log.Close()
			})
			ready := false
			for i := 0; i < 100; i++ {
				r, e := http.Get("http://" + public + "/healthz")
				if e == nil {
					_ = r.Body.Close()
					if r.StatusCode == 200 {
						ready = true
						break
					}
				}
				time.Sleep(50 * time.Millisecond)
			}
			if !ready {
				t.Fatal("fixture Policy did not become ready")
			}
			sql := func(query bool, statement string) string {
				args := []string{}
				if query {
					args = []string{"query"}
				}
				c := exec.Command(sqlTool, args...)
				c.Stdin = strings.NewReader(statement)
				out, e := c.CombinedOutput()
				if e != nil {
					t.Fatalf("owned database fixture: %v: %s", e, out)
				}
				return strings.TrimSpace(string(out))
			}
			sql(false, fmt.Sprintf(`TRUNCATE subjects,resource_pools CASCADE;
INSERT INTO subjects(coder_user_id,username,display_name,tier,status) VALUES('%[1]s','alice','Alice','basic','active');
INSERT INTO budgets(coder_user_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,max_workspaces,scratch_bytes,home_bytes) VALUES('%[1]s',24000,68719476736,0,0,3,0,107374182400);
INSERT INTO ledger(coder_user_id,reserved_cpu,reserved_memory,reserved_workspaces) VALUES('%[1]s',2000,4294967296,1);
INSERT INTO homes(coder_user_id,status,hard_limit_bytes,enforce,volume_name,uid,gid,project_id) VALUES('%[1]s','READY',107374182400,'project-quota','lab-home-11111111111141118111111111111111',10001,10001,100001);
INSERT INTO resource_pools(id,display_name,open) VALUES('cpu','CPU',true);
INSERT INTO reservations(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,state,adds_workspace,build_intent_id,created_at,expires_at,build_id,spec_revision)
VALUES('%[2]s','%[1]s','%[3]s','cpu',2000,4294967296,0,0,0,'RESERVED',true,'99999999-9999-4999-8999-999999999999',now(),now()+interval '10 minutes','%[4]s',1);
INSERT INTO workspace_bindings(workspace_id,workspace_name,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
VALUES('%[3]s','review','%[1]s','cccccccc-cccc-4ccc-8ccc-cccccccccccc','dddddddd-dddd-4ddd-8ddd-dddddddddddd','%[5]s','cpu',2000,4294967296,0,0,0,'%[2]s','%[4]s',now(),1);`, testUser, reservation, testWS, build, testNS))
			k := &fakeKube{applies: map[string]map[string]any{}, objects: map[string][]map[string]any{}}
			if name == "template_deployment_present" {
				// Exact producer shape: top-level labels use app/workspace; the
				// trusted lab.example labels live on spec.template.metadata.
				k.objects["/apis/apps/v1/deployments"] = []map[string]any{{"metadata": map[string]any{"name": "coder-" + testWS, "namespace": testNS,
					"labels": map[string]any{"app": "coder-workspace", "workspace": testWS}}, "spec": map[string]any{"template": map[string]any{"metadata": map[string]any{"labels": map[string]any{project.WorkspaceIDLabel: testWS, project.OwnerIDLabel: testUser}}}}}}
			}
			if name == "list_failure" {
				k.failListFor = map[string]bool{"/apis/batch/v1/jobs": true}
			}
			ks := k.server(t)
			t.Cleanup(ks.Close)
			kc, e := kube.New(ks.URL, "", nil)
			if e != nil {
				t.Fatal(e)
			}
			c := &Controller{Client: kc, Policy: policy.New("http://"+internal, token), Store: &MemoryStore{}, Now: time.Now}
			pass := func(wantError bool) {
				_, e := c.Reconcile(ctx)
				if (e != nil) != wantError {
					t.Fatalf("reconcile error=%v wantError=%v", e, wantError)
				}
			}
			reserved := func() string {
				return sql(true, "SELECT reserved_cpu::text FROM ledger WHERE coder_user_id='"+testUser+"'")
			}
			if name == "list_failure" {
				pass(true)
				if reserved() != "2000" {
					t.Fatal("failed LIST released capacity")
				}
				k.mu.Lock()
				k.failListFor = nil
				k.mu.Unlock()
			}
			pass(false)
			if reserved() != "2000" {
				t.Fatal("single complete scan released capacity")
			}
			pass(false)
			if name == "template_deployment_present" {
				if reserved() != "2000" {
					t.Fatal("template Deployment still exists but its reservation was released")
				}
				return
			}
			if name == "upstream_retry" {
				if reserved() != "2000" {
					t.Fatal("unavailable Coder released capacity")
				}
				mu.Lock()
				unavailable = false
				mu.Unlock()
				pass(false)
			}
			if reserved() != "0" {
				t.Fatalf("two complete scans did not refund: %s", reserved())
			}
			pass(false)
			if reserved() != "0" {
				t.Fatal("replay changed refunded counter")
			}
			if name == "released_then_new_instance" {
				sql(false, fmt.Sprintf(`INSERT INTO reservations(id,subject_id,workspace_id,grant_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,state,adds_workspace,build_intent_id,created_at,expires_at,committed_at,released_at,build_id,spec_revision) SELECT '66666666-6666-4666-8666-666666666666',subject_id,workspace_id,grant_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,'RESERVED',adds_workspace,'77777777-7777-4777-8777-777777777777',now(),now()+interval '10 minutes',NULL,NULL,'ffffffff-ffff-4fff-8fff-ffffffffffff',2 FROM reservations WHERE id='%s';`, reservation))
				sql(false, fmt.Sprintf(`INSERT INTO workspace_bindings(workspace_id,workspace_name,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision) SELECT workspace_id,workspace_name,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,'66666666-6666-4666-8666-666666666666','ffffffff-ffff-4fff-8fff-ffffffffffff',now(),2 FROM workspace_bindings WHERE workspace_id='%s' AND spec_revision=1; UPDATE ledger SET reserved_cpu=2000,reserved_memory=4294967296,reserved_workspaces=1,revision=revision+1 WHERE coder_user_id='%s';`, testWS, testUser))
				pass(false)
				pass(false)
				if reserved() != "0" {
					t.Fatal("a successfully released old generation blocked release of the new one")
				}
			}
		})
	}
}
