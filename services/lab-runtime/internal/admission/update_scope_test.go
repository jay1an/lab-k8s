package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/project"
)

// A forged old object must not unlock placement: the trusted owner and workspace
// labels on both objects have to agree with the reviewed identity.
func TestUpdateScopeForgedOldObjectCannotUnlockNodeName(t *testing.T) {
	provider := &fakeProvider{verdict: decision.Decision{Allow: true}}
	h, api := newHandler(t, provider)
	defer api.Close()
	makePod := func(owner string) map[string]any {
		spec := baseSpec()
		spec["nodeName"] = "lab-t4-01"
		return map[string]any{"apiVersion": "v1", "kind": "Pod", "metadata": map[string]any{
			"name": "ws", "namespace": testNamespace, "labels": map[string]any{
				project.OwnerIDLabel: owner, project.WorkspaceIDLabel: testWorkspace,
				"lab.example/build-id":       "99999999-9999-4999-8999-999999999999",
				"lab.example/reservation-id": "88888888-8888-4888-8888-888888888888",
				"lab.example/spec-revision":  "1"}}, "spec": spec}
	}
	r := requestFor("Pod", makePod(testOwner), provisioner)
	r.Operation = "UPDATE"
	r.Kind = groupVersionKind{Version: "v1", Kind: "Pod"}
	r.OldObject, _ = json.Marshal(makePod("22222222-2222-4222-8222-222222222222"))
	if result := h.Review(context.Background(), r); result.Allowed {
		t.Fatalf("an old object from another owner must not unlock nodeName: %+v", result.Status)
	}
}
