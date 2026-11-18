// lab-runtime-review validates every projection and a complete reconcile through
// a local kubectl proxy. All Kubernetes writes forcibly use dryRun=All; Policy
// reports go only to a local fixture. It never publishes NamespaceReady.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/http/httputil"
	"net/url"
	"os"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/controller"
	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	endpoint := flag.String("proxy", "", "local kubectl proxy URL")
	snapshot := flag.String("snapshot", "", "read-only Policy snapshot file")
	out := flag.String("out", "", "private result JSON file")
	flag.Parse()
	u, err := url.Parse(*endpoint)
	if err != nil || u.Scheme != "http" || u.Hostname() != "127.0.0.1" || u.Port() == "" || u.User != nil || u.Path != "" {
		return fmt.Errorf("an explicit local kubectl proxy is required")
	}
	data, err := os.ReadFile(*snapshot)
	if err != nil {
		return err
	}
	var state policy.DesiredState
	if err := json.Unmarshal(data, &state); err != nil {
		return err
	}
	if err := state.Validate(); err != nil {
		return err
	}
	owners := []string{}
	for _, user := range state.Users {
		if len(user.Workspaces) != 0 {
			return fmt.Errorf("review fixture must not contain live workspaces")
		}
		owners = append(owners, user.UserID)
	}
	if len(owners) != 2 {
		return fmt.Errorf("expected the two pilot owners")
	}
	var mu sync.Mutex
	requests := []map[string]any{}
	proxy := httputil.NewSingleHostReverseProxy(u)
	proxy.Transport = &http.Transport{Proxy: nil}
	direct := proxy.Director
	proxy.Director = func(r *http.Request) {
		direct(r)
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			q := r.URL.Query()
			q.Set("dryRun", "All")
			r.URL.RawQuery = q.Encode()
		}
	}
	proxy.ModifyResponse = func(r *http.Response) error {
		if r.Request.Method != http.MethodGet && r.Request.Method != http.MethodHead {
			mu.Lock()
			requests = append(requests, map[string]any{"method": r.Request.Method, "path": r.Request.URL.Path,
				"dry_run": r.Request.URL.Query().Get("dryRun"), "status": r.StatusCode})
			mu.Unlock()
		}
		return nil
	}
	api := httptest.NewServer(proxy)
	defer api.Close()
	client, err := kube.New(api.URL, "", nil)
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	issues := []string{}
	// Continue across object errors, so a broken LimitRange cannot conceal a
	// later RoleBinding or NetworkPolicy API/schema/RBAC failure.
	st := &desired.State{Version: 1, GeneratedAt: state.GeneratedAt,
		Provisioner: desired.Provisioner{Namespace: state.Provisioner.Namespace, ServiceAccount: state.Provisioner.ServiceAccount,
			ClusterRole: "lab-runtime-provisioner"},
		Coder: desired.Coder{Namespace: state.Coder.Namespace, ServicePort: state.Coder.ServicePort}}
	for _, user := range state.Users {
		wire, _ := json.Marshal(user)
		var du desired.User
		if err := json.Unmarshal(wire, &du); err != nil {
			return err
		}
		du.HomeReady = user.Home.Ready
		du.Quota.ScratchBytes = user.Quota.EphemeralStorageByte
		for _, obj := range project.UserObjects(st, du) {
			if _, err := client.ApplyObject(ctx, project.FieldManager, obj.Resource, obj.Namespace, obj.Name, obj.Body); err != nil {
				issues = append(issues, err.Error())
			}
		}
	}
	reports := []policy.NamespaceStatus{}
	fixture := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet && r.URL.Path == "/internal/v1/runtime/desired-state" {
			_, _ = w.Write(data)
			return
		}
		if r.Method == http.MethodPost && r.URL.Path == "/internal/v1/runtime/namespaces" {
			var body struct {
				Statuses []policy.NamespaceStatus `json:"statuses"`
			}
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
				http.Error(w, "bad report", 400)
				return
			}
			reports = append(reports, body.Statuses...)
			w.WriteHeader(http.StatusAccepted)
			_ = json.NewEncoder(w).Encode(map[string]any{"accepted": len(body.Statuses), "rejected": 0})
			return
		}
		http.NotFound(w, r)
	}))
	defer fixture.Close()
	ctrl := &controller.Controller{Client: client, Policy: policy.New(fixture.URL, "local-review-fixture"),
		Store:     controller.ConfigMapStore{Client: client, Namespace: "lab-runtime-system", Name: "lab-runtime-state"},
		Namespace: "lab-runtime-system", PilotOwners: owners}
	if _, err := ctrl.Reconcile(ctx); err != nil {
		issues = append(issues, err.Error())
	}
	ready := 0
	for _, row := range reports {
		if row.Ready {
			ready++
		}
	}
	if ready != 2 {
		issues = append(issues, fmt.Sprintf("only %d of two local fixture reports were ready", ready))
	}
	allDryRun := len(requests) >= 12
	for _, request := range requests {
		if request["dry_run"] != "All" {
			allDryRun = false
		}
	}
	if !allDryRun {
		issues = append(issues, "expected only server-side dry-run writes for all objects")
	}
	result := map[string]any{"real_kubernetes_api": true, "all_writes_dry_run": allDryRun, "policy_reports_local_only": true,
		"passed": len(issues) == 0, "issues": issues, "requests": requests, "local_fixture_ready_reports": ready}
	raw, err := json.MarshalIndent(result, "", "  ")
	if err != nil {
		return err
	}
	if err := os.WriteFile(*out, raw, 0o600); err != nil {
		return err
	}
	fmt.Printf("real_api_dry_run passed=%v requests=%d issues=%d\n", len(issues) == 0, len(requests), len(issues))
	if len(issues) > 0 {
		return fmt.Errorf("controller API validation failed; see private result")
	}
	return nil
}
