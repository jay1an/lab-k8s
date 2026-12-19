package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/kube"
)

func ordinaryPod() map[string]any {
	dep := deploymentObject()
	tmpl := mapOf(mapOf(dep, "spec"), "template")
	return map[string]any{
		"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{"name": "ws", "namespace": testNamespace, "labels": mapOf(tmpl, "metadata")["labels"]},
		"spec": mapOf(tmpl, "spec"),
	}
}

func TestR50PublishersCannotEnterOrdinaryWorkspacePath(t *testing.T) {
	for _, actor := range []string{
		"system:serviceaccount:lab-publisher:exchange",
		"system:serviceaccount:lab-publisher:exchange-dav",
	} {
		for _, tc := range []struct {
			name string
			obj  map[string]any
			kind string
		}{
			{"deployment", deploymentObject(), "Deployment"},
			{"pod", ordinaryPod(), "Pod"},
			{"home-init", func() map[string]any {
				p := ordinaryPod()
				p["metadata"].(map[string]any)["labels"].(map[string]any)["lab.example/home-init"] = "true"
				return p
			}(), "Pod"},
		} {
			t.Run(actor+"/"+tc.name, func(t *testing.T) {
				p := &fakeProvider{verdict: decision.Decision{Allow: true}}
				h, server := newHandler(t, p)
				defer server.Close()
				h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
				h.ExchangeDAVPublisherNamespace, h.ExchangeDAVPublisherServiceAccount = "lab-publisher", "exchange-dav"
				req := requestFor(tc.kind, tc.obj, actor)
				if tc.kind == "Pod" {
					req.Kind.Group = ""
				}
				out := h.Review(context.Background(), req)
				if out.Allowed {
					t.Fatalf("publisher ordinary %s allowed: %+v", tc.name, out.Status)
				}
				if p.called != 0 {
					t.Fatalf("ordinary Policy called %d times for denied publisher", p.called)
				}
			})
		}
	}
}

func TestR50OrdinaryCoderAndForeignNamespace(t *testing.T) {
	p := &fakeProvider{verdict: decision.Decision{Allow: true, DecisionID: "dec-1"}}
	h, server := newHandler(t, p)
	defer server.Close()
	h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
	h.ExchangeDAVPublisherNamespace, h.ExchangeDAVPublisherServiceAccount = "lab-publisher", "exchange-dav"
	req := requestFor("Deployment", deploymentObject(), provisioner)
	if out := h.Review(context.Background(), req); !out.Allowed {
		t.Fatalf("ordinary Coder workspace rejected: %+v", out.Status)
	}
	if p.called != 1 {
		t.Fatalf("ordinary Coder Policy calls=%d", p.called)
	}
	// The global webhook namespaceSelector is the outer boundary: a publisher
	// identity in an unmanaged namespace remains untouched and calls no Policy.
	foreign := requestFor("Deployment", deploymentObject(), "system:serviceaccount:lab-publisher:exchange")
	foreign.Namespace = "lab-coder-pilot-ws"
	if out := h.Review(context.Background(), foreign); !out.Allowed {
		t.Fatalf("foreign namespace blocked: %+v", out.Status)
	}
	if p.called != 1 {
		t.Fatalf("foreign namespace unexpectedly called Policy: %d", p.called)
	}
}

func TestR50PublisherIdentityObjectMismatchDeniedBeforePolicy(t *testing.T) {
	// Bootstrap identity with a DAV Deployment.
	p := &fakeProvider{verdict: decision.Decision{Allow: true}}
	server, ns := newFakeAPI(t)
	defer server.Close()
	_ = ns
	client := mustR50Client(t, server.URL)
	var dav map[string]any
	if err := json.Unmarshal(fixtureBytes(t, "testdata/r50_w4_dav.json"), &dav); err != nil {
		t.Fatal(err)
	}
	h := &Handler{Client: client, Decisions: p, Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime",
		ExchangePublisherNamespace: "lab-publisher", ExchangePublisherServiceAccount: "exchange",
		ExchangeDAVPublisherNamespace: "lab-publisher", ExchangeDAVPublisherServiceAccount: "exchange-dav",
		ExchangeDAVImage: "lab.local/lab-exchange-dav@sha256:" + "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
	req := requestFor("Deployment", dav, "system:serviceaccount:lab-publisher:exchange")
	if out := h.Review(context.Background(), req); out.Allowed || p.called != 0 {
		t.Fatalf("bootstrap identity reached DAV path: allowed=%t calls=%d %+v", out.Allowed, p.called, out.Status)
	}
	// DAV identity with a bootstrap Pod.
	h.ExchangeBootstrapImage = "lab.local/lab-exchange-bootstrap@sha256:" + "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	var plan struct {
		Pod map[string]any `json:"pod"`
	}
	if err := json.Unmarshal(fixtureBytes(t, "testdata/r50_w1_bootstrap.json"), &plan); err != nil {
		t.Fatal(err)
	}
	bootReq := requestFor("Pod", plan.Pod, "system:serviceaccount:lab-publisher:exchange-dav")
	if out := h.Review(context.Background(), bootReq); out.Allowed || p.called != 0 {
		t.Fatalf("DAV identity reached bootstrap path: allowed=%t calls=%d %+v", out.Allowed, p.called, out.Status)
	}
	// A DAV publisher still cannot use a DAV Pod (only a Deployment is its path).
	davPod := map[string]any{"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{"name": "exchange-dav-pod", "namespace": testNamespace,
		"labels": mapOf(mapOf(mapOf(dav, "spec"), "template"), "metadata")["labels"]}, "spec": mapOf(mapOf(mapOf(dav, "spec"), "template"), "spec")}
	req = requestFor("Pod", davPod, "system:serviceaccount:lab-publisher:exchange-dav")
	req.Kind.Group = ""
	if out := h.Review(context.Background(), req); out.Allowed || p.called != 0 {
		t.Fatalf("DAV publisher reached non-Deployment DAV path: allowed=%t calls=%d %+v", out.Allowed, p.called, out.Status)
	}
}

func mustR50Client(t *testing.T, url string) *kube.Client {
	t.Helper()
	client, err := kube.New(url, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	return client
}
