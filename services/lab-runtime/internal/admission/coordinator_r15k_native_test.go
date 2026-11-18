package admission

import (
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

// The API server adds these two named, bounded tolerations to an ordinary Pod.
// The Deployment template has neither: admission must evaluate the final Pod.
func TestCoordinatorR15KNativeDefaultTolerations(t *testing.T) {
	spec := baseSpec()
	spec["tolerations"] = []any{
		map[string]any{"key": "node.kubernetes.io/not-ready", "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": 300},
		map[string]any{"key": "node.kubernetes.io/unreachable", "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": 300},
	}
	if violations := StaticViolations(parsePod(t, spec), decision.Constraints{}); len(violations) != 0 {
		t.Fatalf("native defaulted Pod is incorrectly denied: %v", violations)
	}
}

func TestCoordinatorR15KNativeExceptionRemainsNarrow(t *testing.T) {
	for _, item := range []struct {
		name string
		tol  map[string]any
	}{
		{"wildcard", map[string]any{"operator": "Exists", "effect": "NoSchedule"}},
		{"control_plane", map[string]any{"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule"}},
		{"unbounded", map[string]any{"key": "node.kubernetes.io/not-ready", "operator": "Exists", "effect": "NoExecute"}},
		{"other_effect", map[string]any{"key": "node.kubernetes.io/not-ready", "operator": "Exists", "effect": "NoSchedule", "tolerationSeconds": 300}},
		{"too_long", map[string]any{"key": "node.kubernetes.io/unreachable", "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": 301}},
	} {
		t.Run(item.name, func(t *testing.T) {
			spec := baseSpec()
			spec["tolerations"] = []any{item.tol}
			if violations := StaticViolations(parsePod(t, spec), decision.Constraints{}); len(violations) == 0 {
				t.Fatal("invalid toleration was allowed")
			}
		})
	}
}
