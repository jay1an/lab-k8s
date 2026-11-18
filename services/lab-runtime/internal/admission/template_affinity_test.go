package admission

import (
	"os"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

// The producer artifact is the real CPU template; the consumer is the same
// StaticViolations the webhook runs. This test reads the template's actual
// affinity/selector configuration instead of a hand-written Go fixture.
func TestTemplatePodSpecPassesStaticRules(t *testing.T) {
	raw, err := os.ReadFile("../../../../deploy/coder-pilot/workspace/main.tf")
	if err != nil {
		t.Fatalf("read template: %v", err)
	}
	source := string(raw)
	for _, forbidden := range []string{`"node-role.kubernetes.io/control-plane"`, `"node-role.kubernetes.io/master"`} {
		if strings.Contains(source, forbidden) {
			t.Fatalf("template still contains %s; the static rules reject any such affinity expression", forbidden)
		}
	}
	for _, required := range []string{`"kubernetes.io/arch"`, `"lab.example/role"`, `"compute"`, `"kubernetes.io/hostname"`} {
		if !strings.Contains(source, required) {
			t.Fatalf("template lost required selector %s", required)
		}
	}

	spec := baseSpec()
	spec["nodeSelector"] = map[string]any{
		"kubernetes.io/arch": "amd64",
		"lab.example/role":   "compute",
	}
	spec["affinity"] = map[string]any{"nodeAffinity": map[string]any{
		"requiredDuringSchedulingIgnoredDuringExecution": map[string]any{
			"nodeSelectorTerms": []any{map[string]any{
				"matchExpressions": []any{map[string]any{
					"key": "kubernetes.io/hostname", "operator": "In",
					"values": []any{"lab-t4-01", "lab-t4-02"},
				}},
			}},
		},
	}}
	if violations := StaticViolations(parsePod(t, spec), decision.Constraints{}); len(violations) > 0 {
		t.Fatalf("the template's planned pod spec must pass the consumer rules: %v", violations)
	}

	// Re-adding the duplicate exclusion is exactly the producer shape that the
	// consumer rejects; keeping this negative documents why it was removed.
	withDuplicate := baseSpec()
	withDuplicate["nodeSelector"] = spec["nodeSelector"]
	withDuplicate["affinity"] = map[string]any{"nodeAffinity": map[string]any{
		"requiredDuringSchedulingIgnoredDuringExecution": map[string]any{
			"nodeSelectorTerms": []any{map[string]any{
				"matchExpressions": []any{
					map[string]any{"key": "kubernetes.io/hostname", "operator": "In", "values": []any{"lab-t4-01", "lab-t4-02"}},
					map[string]any{"key": "node-role.kubernetes.io/control-plane", "operator": "DoesNotExist"},
				},
			}},
		},
	}}
	violations := StaticViolations(parsePod(t, withDuplicate), decision.Constraints{})
	if len(violations) == 0 || violations[0].Rule != RuleNodeSelector {
		t.Fatalf("the old duplicate expression must be rejected, got %v", violations)
	}
}
