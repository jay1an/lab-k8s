package admission

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

const (
	testOwner     = "585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
	testNamespace = "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e"
	testWorkspace = "06363c30-4869-437a-bc36-b40b36500fe7"
	provisioner   = "system:serviceaccount:lab-coder-pilot:coder"
)

type fakeProvider struct {
	verdict decision.Decision
	err     error
	called  int
	subject decision.Subject
	request decision.Request
}

func (f *fakeProvider) Name() string { return "fake" }

func (f *fakeProvider) Decide(_ context.Context, subject decision.Subject, request decision.Request) (decision.Decision, error) {
	f.called++
	f.subject = subject
	f.request = request
	return f.verdict, f.err
}

func newFakeAPI(t *testing.T) (*httptest.Server, map[string]any) {
	t.Helper()
	namespace := map[string]any{
		"apiVersion": "v1", "kind": "Namespace",
		"metadata": map[string]any{
			"name": testNamespace,
			"labels": map[string]any{
				project.ManagedByLabel: project.ManagedByValue,
				project.OwnerIDLabel:   testOwner,
				project.OwnerTierLabel: "gpu",
			},
			"annotations": map[string]any{
				project.HomeClaimAnno:          "home-alice",
				project.ScratchClassAnno:       "scratch-local",
				project.ExchangeStorageAnno:    "11111111111111111111111111111111",
				project.ExchangeClaimAnno:      "exchange-11111111111111111111111111111111",
				project.ExchangePhaseAnno:      "pending",
				project.ExchangeGenerationAnno: "1",
				project.ExchangeUIDAnno:        "31011",
			},
		},
	}
	objects := map[string]map[string]any{
		"/api/v1/namespaces/" + testNamespace: namespace,
		"/api/v1/namespaces/" + testNamespace + "/persistentvolumeclaims/exchange-11111111111111111111111111111111": {
			"metadata": map[string]any{"name": "exchange-11111111111111111111111111111111", "namespace": testNamespace,
				"uid": "00000000-0000-0000-0000-000000000065", "labels": map[string]any{project.OwnerIDLabel: testOwner},
				"annotations": map[string]any{project.ExchangeEnabledAnno: "true", project.StorageIDLabel: "11111111111111111111111111111111",
					project.ExchangeStorageAnno: "11111111111111111111111111111111", project.BootstrapGenerationLabel: "1"}},
			"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "accessModes": []any{"ReadWriteMany"},
				"volumeName": "pvc-00000000-0000-0000-0000-000000000065",
				"resources":  map[string]any{"requests": map[string]any{"storage": "10Gi"}}},
			"status": map[string]any{"phase": "Bound"},
		},
		"/api/v1/persistentvolumes/pvc-00000000-0000-0000-0000-000000000065": {
			"metadata": map[string]any{"name": "pvc-00000000-0000-0000-0000-000000000065"},
			"spec": map[string]any{"storageClassName": project.ExchangeStorageClass, "persistentVolumeReclaimPolicy": "Retain",
				"accessModes": []any{"ReadWriteMany"}, "capacity": map[string]any{"storage": "10Gi"},
				"claimRef": map[string]any{"name": "exchange-11111111111111111111111111111111", "namespace": testNamespace, "uid": "00000000-0000-0000-0000-000000000065"},
				"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": "pvc-00000000-0000-0000-0000-000000000065"}},
		},
		"/api/v1/namespaces/" + testNamespace + "/persistentvolumeclaims/home-alice": {
			"metadata": map[string]any{"name": "home-alice", "namespace": testNamespace, "uid": "pvc-current",
				"labels": map[string]any{project.OwnerIDLabel: testOwner}},
			"spec": map[string]any{"storageClassName": "lab-home-longhorn", "volumeName": "pvc-dynamic",
				"accessModes": []any{"ReadWriteMany"}},
			"status": map[string]any{"phase": "Bound"}},
		"/apis/apps/v1/namespaces/" + testNamespace + "/replicasets/ws-abc": {
			"metadata": map[string]any{
				"name": "ws-abc", "namespace": testNamespace,
				"labels": map[string]any{project.OwnerIDLabel: testOwner},
				"ownerReferences": []any{map[string]any{
					"apiVersion": "apps/v1", "kind": "Deployment", "name": "ws",
					"uid": testWorkspace, "controller": true,
				}},
			},
			"spec": map[string]any{"template": map[string]any{"metadata": map[string]any{"labels": map[string]any{
				project.WorkspaceIDLabel: testWorkspace,
			}}}},
		},
		"/apis/apps/v1/namespaces/" + testNamespace + "/deployments/ws": {
			"metadata": map[string]any{
				"name": "ws", "namespace": testNamespace,
				"labels": map[string]any{project.OwnerIDLabel: testOwner},
			},
			"spec": map[string]any{"template": map[string]any{"metadata": map[string]any{"labels": map[string]any{
				project.WorkspaceIDLabel: testWorkspace,
			}}}},
		},
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		obj, ok := objects[r.URL.Path]
		if !ok {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(obj)
	}))
	return server, namespace
}

func newHandler(t *testing.T, provider decision.Provider) (*Handler, *httptest.Server) {
	t.Helper()
	server, _ := newFakeAPI(t)
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatalf("kube client: %v", err)
	}
	return &Handler{
		Client:                    client,
		Decisions:                 provider,
		Namespace:                 "lab-runtime-system",
		ServiceAccount:            "lab-runtime",
		ProvisionerNamespace:      "lab-coder-pilot",
		ProvisionerServiceAccount: "coder",
	}, server
}

func deploymentObject() map[string]any {
	spec := baseSpec()
	return map[string]any{
		"apiVersion": "apps/v1",
		"kind":       "Deployment",
		"metadata": map[string]any{
			"name": "ws", "namespace": testNamespace,
			"labels": map[string]any{project.OwnerIDLabel: testOwner},
		},
		"spec": map[string]any{
			"replicas": 1,
			"strategy": map[string]any{"type": "Recreate"},
			"template": map[string]any{
				"metadata": map[string]any{"labels": map[string]any{
					project.WorkspaceIDLabel:     testWorkspace,
					"lab.example/build-id":       "99999999-9999-4999-8999-999999999999",
					"lab.example/reservation-id": "88888888-8888-4888-8888-888888888888",
					"lab.example/spec-revision":  "1",
					"app":                        "coder-workspace",
				}},
				"spec": spec,
			},
		},
	}
}

func requestFor(kind string, obj map[string]any, username string) *admissionRequest {
	raw, _ := json.Marshal(obj)
	return &admissionRequest{
		UID:       "uid-1",
		Kind:      groupVersionKind{Group: "apps", Version: "v1", Kind: kind},
		Namespace: testNamespace,
		Operation: "CREATE",
		Name:      "ws",
		UserInfo:  userInfo{Username: username, Groups: []string{"system:authenticated"}},
		Object:    raw,
	}
}

func TestAllowsProvisionerDeployment(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true, DecisionID: "dec-1"}}
	handler, server := newHandler(t, provider)
	defer server.Close()

	resp := handler.Review(context.Background(), requestFor("Deployment", deploymentObject(), provisioner))
	if !resp.Allowed {
		t.Fatalf("expected allow, got %+v", resp.Status)
	}
	if provider.called != 1 {
		t.Fatalf("policy backend calls = %d", provider.called)
	}
	if provider.subject.UserID != testOwner || provider.subject.WorkspaceID != testWorkspace {
		t.Fatalf("subject = %+v", provider.subject)
	}
	if provider.request.GPU != 0 || provider.request.CPU != 4000 {
		t.Fatalf("request = %+v", provider.request)
	}
	if resp.AuditAnnotations["lab.example/decision-id"] != "dec-1" {
		t.Fatalf("audit annotations = %v", resp.AuditAnnotations)
	}
}

func TestUnmanagedNamespaceIsNotOurBusiness(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	req := requestFor("Deployment", deploymentObject(), provisioner)
	req.Namespace = "lab-coder-pilot-ws"
	if resp := handler.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("a foreign namespace must be ignored: %+v", resp.Status)
	}
	if provider.called != 0 {
		t.Fatal("the policy backend must not be consulted for a foreign namespace")
	}
}

func TestRejectsUnknownCaller(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	resp := handler.Review(context.Background(), requestFor("Deployment", deploymentObject(), "system:serviceaccount:coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e:alice"))
	if resp.Allowed {
		t.Fatal("a tenant service account must not create workloads")
	}
	if !strings.Contains(resp.Status.Message, decision.CodeAccessDenied) {
		t.Fatalf("message = %s", resp.Status.Message)
	}
}

func TestRejectsMissingWorkspaceBinding(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	obj := deploymentObject()
	labels := obj["spec"].(map[string]any)["template"].(map[string]any)["metadata"].(map[string]any)["labels"].(map[string]any)
	delete(labels, project.WorkspaceIDLabel)
	resp := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner))
	if resp.Allowed {
		t.Fatal("a workload without a workspace binding must be rejected")
	}
}

func TestRejectsForeignOwnerLabel(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	obj := deploymentObject()
	labels := obj["spec"].(map[string]any)["template"].(map[string]any)["metadata"].(map[string]any)["labels"].(map[string]any)
	labels[project.OwnerIDLabel] = "00000000-0000-0000-0000-000000000001"
	resp := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner))
	if resp.Allowed {
		t.Fatal("a workload must not claim a different owner than its namespace")
	}
}

func TestBackendDenialsKeepTheirCode(t *testing.T) {
	for _, code := range []string{decision.CodeApprovalRequired, decision.CodeQuotaExceeded, decision.CodeHomeNotReady, decision.CodeGrantExpired} {
		t.Run(code, func(t *testing.T) {
			provider := &fakeProvider{verdict: decision.Decision{Allow: false, Code: code, Reason: "denied by policy"}}
			handler, server := newHandler(t, provider)
			defer server.Close()
			resp := handler.Review(context.Background(), requestFor("Deployment", deploymentObject(), provisioner))
			if resp.Allowed {
				t.Fatalf("%s must deny", code)
			}
			if !strings.Contains(resp.Status.Message, code) {
				t.Fatalf("message %q should carry %s", resp.Status.Message, code)
			}
		})
	}
}

func TestFailsClosedWhenBackendIsDown(t *testing.T) {
	provider := &fakeProvider{err: errors.New("connection refused")}
	handler, server := newHandler(t, provider)
	defer server.Close()
	resp := handler.Review(context.Background(), requestFor("Deployment", deploymentObject(), provisioner))
	if resp.Allowed {
		t.Fatal("managed creation must fail closed when the policy backend is unavailable")
	}
	if !strings.Contains(resp.Status.Message, decision.CodePolicyUnavailable) {
		t.Fatalf("message = %s", resp.Status.Message)
	}
	if handler.Stats().Failed != 1 {
		t.Fatalf("stats = %+v", handler.Stats())
	}
}

func TestSuspendedAccountCannotStart(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	handler.Client = renamedNamespaceClient(t, map[string]any{project.SuspendedLabel: "true"})
	resp := handler.Review(context.Background(), requestFor("Deployment", deploymentObject(), provisioner))
	if resp.Allowed {
		t.Fatal("a suspended account must not create workloads")
	}
	if provider.called != 0 {
		t.Fatal("a suspended account must be rejected before the backend is asked")
	}
}

func TestControllerCreatedPodFollowsTheOwnerChain(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()

	pod := map[string]any{
		"apiVersion": "v1", "kind": "Pod",
		"metadata": map[string]any{
			"name": "ws-abc-xyz", "namespace": testNamespace,
			"labels": map[string]any{
				project.WorkspaceIDLabel:     testWorkspace,
				project.OwnerIDLabel:         testOwner,
				"lab.example/build-id":       "99999999-9999-4999-8999-999999999999",
				"lab.example/reservation-id": "88888888-8888-4888-8888-888888888888",
				"lab.example/spec-revision":  "1",
			},
			"ownerReferences": []any{map[string]any{
				"apiVersion": "apps/v1", "kind": "ReplicaSet", "name": "ws-abc", "controller": true,
			}},
		},
		"spec": baseSpec(),
	}
	resp := handler.Review(context.Background(), requestFor("Pod", pod, "system:serviceaccount:kube-system:replicaset-controller"))
	if !resp.Allowed {
		t.Fatalf("a controller-created pod with a valid chain must be allowed: %+v", resp.Status)
	}

	pod["metadata"].(map[string]any)["ownerReferences"] = []any{map[string]any{
		"apiVersion": "apps/v1", "kind": "ReplicaSet", "name": "missing-rs", "controller": true,
	}}
	resp = handler.Review(context.Background(), requestFor("Pod", pod, "system:serviceaccount:kube-system:replicaset-controller"))
	if resp.Allowed {
		t.Fatal("an unresolvable owner chain must be rejected")
	}
}

func TestControllerMustOwnWhatItCreates(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	pod := map[string]any{
		"apiVersion": "v1", "kind": "Pod",
		"metadata": map[string]any{
			"name": "orphan", "namespace": testNamespace,
			"labels": map[string]any{project.WorkspaceIDLabel: testWorkspace},
		},
		"spec": baseSpec(),
	}
	resp := handler.Review(context.Background(), requestFor("Pod", pod, "system:serviceaccount:kube-system:replicaset-controller"))
	if resp.Allowed {
		t.Fatal("a controller must not create orphaned pods")
	}
}

func TestProviderConstraintsGateVolumeClaims(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true, Constraints: decision.Constraints{
		VolumeClaims: []string{"home-alice"},
	}}}
	handler, server := newHandler(t, provider)
	defer server.Close()

	obj := deploymentObject()
	podSpec := obj["spec"].(map[string]any)["template"].(map[string]any)["spec"].(map[string]any)
	podSpec["volumes"] = []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-bob"}}}
	resp := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner))
	if resp.Allowed {
		t.Fatal("a PVC bound to another account must be rejected")
	}
	if resp.AuditAnnotations["lab.example/rule"] != RuleVolumeClaim {
		t.Fatalf("audit annotations = %v", resp.AuditAnnotations)
	}
}

func TestHTTPAdmissionReview(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()

	req := requestFor("Deployment", deploymentObject(), provisioner)
	raw, _ := json.Marshal(map[string]any{
		"apiVersion": "admission.k8s.io/v1", "kind": "AdmissionReview", "request": req,
	})
	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/validate", bytes.NewReader(raw)))
	if recorder.Code != http.StatusOK {
		t.Fatalf("status = %d, body = %s", recorder.Code, recorder.Body.String())
	}
	var out reviewResponse
	if err := json.Unmarshal(recorder.Body.Bytes(), &out); err != nil {
		t.Fatalf("decode: %v", err)
	}
	if !out.Response.Allowed || out.Response.UID != "uid-1" {
		t.Fatalf("response = %+v", out.Response)
	}

	stats := httptest.NewRecorder()
	handler.ServeHTTP(stats, httptest.NewRequest(http.MethodGet, "/stats", nil))
	if !strings.Contains(stats.Body.String(), `"allowed":1`) {
		t.Fatalf("stats = %s", stats.Body.String())
	}
}

func TestScaleSubresourceIsDenied(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	req := requestFor("Deployment", deploymentObject(), provisioner)
	req.SubResource = "scale"
	resp := handler.Review(context.Background(), req)
	if resp.Allowed {
		t.Fatal("scaling a workspace through the scale subresource must be denied")
	}
	if !strings.Contains(resp.Status.Message, "may not be scaled") {
		t.Fatalf("message = %s", resp.Status.Message)
	}
}

func TestSchedulerMayBindPods(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	req := requestFor("Pod", deploymentObject(), "system:kube-scheduler")
	req.SubResource = "binding"
	if resp := handler.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("the scheduler must be able to bind pods: %+v", resp.Status)
	}
	req.UserInfo.Username = provisioner
	if resp := handler.Review(context.Background(), req); resp.Allowed {
		t.Fatal("the provisioner must not bind pods to nodes")
	}
}

func TestMetricsExposeCounters(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: false, Code: decision.CodeApprovalRequired, Reason: "needs approval"}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	if resp := handler.Review(context.Background(), requestFor("Deployment", deploymentObject(), provisioner)); resp.Allowed {
		t.Fatal("expected a denial")
	}
	body := handler.Metrics()
	for _, want := range []string{
		`lab_runtime_admission_decisions_total{decision="deny",code="APPROVAL_REQUIRED"} 1`,
		"lab_runtime_admission_backend_failures_total 0",
	} {
		if !strings.Contains(body, want) {
			t.Fatalf("metrics missing %q:\n%s", want, body)
		}
	}
	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/metrics", nil))
	if !strings.Contains(recorder.Body.String(), "lab_runtime_admission_decisions_total") {
		t.Fatalf("metrics endpoint = %s", recorder.Body.String())
	}
}

func TestMalformedReviewIsRejected(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	handler, server := newHandler(t, provider)
	defer server.Close()
	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/validate", strings.NewReader(`{"apiVersion":"admission.k8s.io/v1beta1"}`)))
	if recorder.Code != http.StatusBadRequest {
		t.Fatalf("status = %d", recorder.Code)
	}
}

func renamedNamespaceClient(t *testing.T, extraLabels map[string]any) *kube.Client {
	t.Helper()
	labels := map[string]any{
		project.ManagedByLabel: project.ManagedByValue,
		project.OwnerIDLabel:   testOwner,
	}
	for k, v := range extraLabels {
		labels[k] = v
	}
	ns := map[string]any{"metadata": map[string]any{"name": testNamespace, "labels": labels}}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/v1/namespaces/"+testNamespace {
			http.NotFound(w, r)
			return
		}
		_ = json.NewEncoder(w).Encode(ns)
	}))
	t.Cleanup(server.Close)
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	return client
}

var _ = fmt.Sprintf
