package admission

import (
	"context"
	"testing"
)

// W5 R31L: adjacent negatives through the full Handler.Review using the real
// Policy decision JSON, not a hand-built Constraints object.
func TestW5R31LPublicAdjacentNegatives(t *testing.T) {
	t.Run("server-approval-removed", func(t *testing.T) {
		provider, calls := r31JProvider(t, func(payload map[string]any) {
			delete(payload["constraints"].(map[string]any), "public_volume_claims")
		})
		handler := r31JHandler(t, provider)
		obj := deploymentObject()
		obj["spec"].(map[string]any)["template"].(map[string]any)["spec"] = r31JSpec(true)
		response := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner))
		if response.Allowed {
			t.Fatalf("public claim without server approval allowed; policy_calls=%d", *calls)
		}
	})
	t.Run("public-mount-writable", func(t *testing.T) {
		provider, _ := r31JProvider(t)
		handler := r31JHandler(t, provider)
		spec := r31JSpec(true)
		spec["volumes"].([]any)[1].(map[string]any)["persistentVolumeClaim"].(map[string]any)["readOnly"] = false
		containerOf(spec)["volumeMounts"].([]any)[1].(map[string]any)["readOnly"] = false
		obj := deploymentObject()
		obj["spec"].(map[string]any)["template"].(map[string]any)["spec"] = spec
		response := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner))
		if response.Allowed {
			t.Fatal("writable public mount allowed through full Handler.Review")
		}
	})
}
