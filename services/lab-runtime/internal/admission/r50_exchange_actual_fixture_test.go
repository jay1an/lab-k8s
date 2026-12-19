package admission

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

func fixtureBytes(t *testing.T, path string) []byte {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return []byte(strings.ReplaceAll(string(raw), "00000000-0000-4000-8000-000000000001", testOwner))
}

func TestR50ActualW1Bootstrap(t *testing.T) {
	var plan struct {
		Pod map[string]any `json:"pod"`
	}
	if err := json.Unmarshal(fixtureBytes(t, "testdata/r50_w1_bootstrap.json"), &plan); err != nil {
		t.Fatal(err)
	}
	h, server := newHandler(t, &fakeProvider{})
	defer server.Close()
	h.ExchangePublisherNamespace, h.ExchangePublisherServiceAccount = "lab-publisher", "exchange"
	h.ExchangeBootstrapImage = "lab.local/lab-exchange-bootstrap@sha256:" + strings.Repeat("a", 64)
	req := requestFor("Pod", plan.Pod, "system:serviceaccount:lab-publisher:exchange")
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("actual W1 bootstrap rejected: %+v", resp.Status)
	}
}

func TestR50ActualW4DAV(t *testing.T) {
	server, ns := newFakeAPI(t)
	defer server.Close()
	annotations := ns["metadata"].(map[string]any)["annotations"].(map[string]any)
	annotations[project.ExchangePhaseAnno] = "ready"
	annotations[project.ExchangePVCUIDAnno] = "00000000-0000-0000-0000-000000000065"
	annotations[project.ExchangeVolumeHandleAnno] = "pvc-00000000-0000-0000-0000-000000000065"
	client, err := kube.New(server.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	var obj map[string]any
	if err := json.Unmarshal(fixtureBytes(t, "testdata/r50_w4_dav.json"), &obj); err != nil {
		t.Fatal(err)
	}
	h := &Handler{Client: client, Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime",
		ExchangePublisherNamespace: "lab-publisher", ExchangePublisherServiceAccount: "exchange",
		ExchangeDAVImage: "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)}
	req := requestFor("Deployment", obj, "system:serviceaccount:lab-publisher:exchange")
	if resp := h.Review(context.Background(), req); !resp.Allowed {
		t.Fatalf("actual W4 DAV rejected: %+v", resp.Status)
	}
}
