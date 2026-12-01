package admission

import (
	"lab.example.org/lab-runtime/internal/decision"
	"testing"
)

func r31PublicSpec() map[string]any {
	s := baseSpec()
	s["volumes"] = []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-owner"}}, map[string]any{"name": "models", "persistentVolumeClaim": map[string]any{"claimName": "models", "readOnly": true}}}
	containerOf(s)["volumeMounts"] = []any{map[string]any{"name": "home", "mountPath": "/home/user"}, map[string]any{"name": "models", "mountPath": "/models", "readOnly": true}}
	return s
}

func TestCoordinatorR31PublicHomeAndLegacyDecision(t *testing.T) {
	t.Run("approved-public-with-real-home-constraints", func(t *testing.T) {
		c := decision.Constraints{HomeClaim: "home-owner", VolumeClaims: []string{"home-owner"}, PublicVolumeClaims: []string{"models"}}
		if got := StaticViolations(parsePod(t, r31PublicSpec()), c); len(got) > 0 {
			t.Fatalf("approved public claim rejected once HomeClaim is present: %v", got)
		}
	})
	t.Run("legacy-general-allowlist-must-not-authorise-public-write", func(t *testing.T) {
		s := r31PublicSpec()
		s["volumes"].([]any)[1].(map[string]any)["persistentVolumeClaim"].(map[string]any)["readOnly"] = false
		containerOf(s)["volumeMounts"].([]any)[1].(map[string]any)["readOnly"] = false
		c := decision.Constraints{HomeClaim: "home-owner", VolumeClaims: []string{"home-owner", "datasets", "models"}}
		if got := rules(StaticViolations(parsePod(t, s), c)); !got[RuleVolumeClaim] {
			t.Fatalf("legacy W2 general allowlist silently permits writable public mount: %v", got)
		}
	})
	t.Run("approved-public-reference-must-also-be-read-only", func(t *testing.T) {
		s := r31PublicSpec()
		s["volumes"].([]any)[1].(map[string]any)["persistentVolumeClaim"].(map[string]any)["readOnly"] = false
		c := decision.Constraints{VolumeClaims: []string{"home-owner"}, PublicVolumeClaims: []string{"models"}}
		if got := rules(StaticViolations(parsePod(t, s), c)); !got[RuleVolumeClaim] {
			t.Fatalf("writable public claim reference was accepted: %v", got)
		}
	})
}
