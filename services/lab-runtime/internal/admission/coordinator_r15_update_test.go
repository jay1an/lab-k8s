package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

func TestCoordinatorR15ScheduledPodMetadataUpdate(t *testing.T) {
	for _, tc := range []struct {
		name, operation, oldNode, newNode string
		allowed                           bool
	}{
		{"create before scheduling", "CREATE", "", "", true},
		{"create cannot pin node", "CREATE", "", "lab-t4-01", false},
		{"update preserves scheduler placement", "UPDATE", "lab-t4-01", "lab-t4-01", true},
		{"update cannot move node", "UPDATE", "lab-t4-01", "lab-t4-02", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
			h, api := newHandler(t, provider)
			defer api.Close()
			makePod := func(node string) map[string]any {
				spec := baseSpec()
				if node != "" {
					spec["nodeName"] = node
				}
				return map[string]any{"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{
					"name": "ws", "namespace": testNamespace, "labels": map[string]any{
						project.OwnerIDLabel: testOwner, project.WorkspaceIDLabel: testWorkspace,
						"lab.example/build-id":       "99999999-9999-4999-8999-999999999999",
						"lab.example/reservation-id": "88888888-8888-4888-8888-888888888888",
						"lab.example/spec-revision":  "1"}}, "spec": spec}
			}
			r := requestFor("Pod", makePod(tc.newNode), provisioner)
			r.Operation = tc.operation
			r.Kind = groupVersionKind{Version: "v1", Kind: "Pod"}
			if tc.operation == "UPDATE" {
				r.OldObject, _ = json.Marshal(makePod(tc.oldNode))
			}
			result := h.Review(context.Background(), r)
			if result.Allowed != tc.allowed {
				t.Fatalf("expected allowed=%v, got %v: %+v", tc.allowed, result.Allowed, result.Status)
			}
		})
	}
}
