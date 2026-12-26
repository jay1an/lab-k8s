package admission

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

// The same object must pass both the cheap local preflight and the limits
// returned by Policy. Verify where a rejection occurs, not just the result.
func TestWorkspaceAuthorizationOrder(t *testing.T) {
	cases := []struct {
		name   string
		mutate func(map[string]any)
		cpu    int64
		calls  int
		allow  bool
	}{
		{"incomplete reservation", func(template map[string]any) {
			delete(template["metadata"].(map[string]any)["labels"].(map[string]any), "lab.example/build-id")
		}, 4000, 0, false},
		{"local restriction", func(template map[string]any) {
			template["spec"].(map[string]any)["hostNetwork"] = true
		}, 4000, 0, false},
		{"over grant", nil, 3999, 1, false},
		{"at grant", nil, 4000, 1, true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			obj := deploymentObject()
			if tc.mutate != nil {
				tc.mutate(obj["spec"].(map[string]any)["template"].(map[string]any))
			}
			provider := &fakeProvider{verdict: decision.Decision{Allow: true, Constraints: decision.Constraints{MaxCPU: tc.cpu}}}
			h, server := newHandler(t, provider)
			defer server.Close()
			got := h.Review(context.Background(), requestFor("Deployment", obj, provisioner))
			if got.Allowed != tc.allow || provider.called != tc.calls {
				t.Fatalf("allow=%t policy calls=%d status=%+v", got.Allowed, provider.called, got.Status)
			}
			if tc.calls == 1 {
				r := provider.request
				if r.Pool != PoolCPU || r.CPU != 4000 || r.Memory != 16<<30 || r.GPU != 0 || r.Containers != 1 {
					t.Fatalf("incorrect accounting: %+v", r)
				}
			}
			if tc.calls == 1 && !tc.allow && (got.Status == nil || !strings.Contains(got.Status.Message, "CPU")) {
				t.Fatalf("unexpected refusal: %+v", got.Status)
			}
		})
	}
}
