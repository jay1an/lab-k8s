package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

func TestCoordinatorScheduledHomeInitIsObservedWithoutReapply(t *testing.T) {
	for _, phase := range []string{"Running", "Succeeded"} {
		t.Run(phase, func(t *testing.T) {
			const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
			task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS,
				QuotaBytes: 1 << 30, Attempt: 2, LeaseID: "lease-2"}
			_, pod := HomeInitPodObject(image, task, policy.HomeClaimFor(testUser), "pvc-current", testNS, 31011, 31011)
			pod["metadata"].(map[string]any)["uid"] = "scheduled-init-instance"
			pod["spec"].(map[string]any)["nodeName"] = "lab-t4-02"
			pod["status"] = map[string]any{"phase": phase}
			patches := 0
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.Header().Set("Content-Type", "application/json")
				switch r.Method {
				case http.MethodGet:
					_ = json.NewEncoder(w).Encode(pod)
				case http.MethodPatch:
					patches++
					w.WriteHeader(http.StatusForbidden)
					_, _ = w.Write([]byte(`{"message":"SECURITY_RULE: Home init may not use host namespaces or a fixed node"}`))
				case http.MethodDelete:
					_, _ = w.Write([]byte(`{}`))
				}
			}))
			defer server.Close()
			p := &fakePolicy{}
			ctrl := newController(t, &fakeKube{applies: map[string]map[string]any{}}, p)
			client, err := kube.New(server.URL, "", nil)
			if err != nil {
				t.Fatal(err)
			}
			ctrl.Client, ctrl.StoragePolicy, ctrl.HomeInitImage = client, ctrl.Policy, image
			ready, err := ctrl.ensureHomeInit(context.Background(), task, policy.HomeClaimFor(testUser), "pvc-current", testNS, 31011, 31011)
			if err != nil {
				t.Fatalf("observe existing scheduled %s init: %v", phase, err)
			}
			wantInit := 0
			if phase == "Succeeded" {
				wantInit = 1
			}
			if patches != 0 || ready != (phase == "Succeeded") || len(p.homeInitBodies) != wantInit {
				t.Fatalf("patches=%d ready=%v init_reports=%d", patches, ready, len(p.homeInitBodies))
			}
		})
	}
}
