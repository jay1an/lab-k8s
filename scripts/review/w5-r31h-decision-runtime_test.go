package admission

import (
	"encoding/json"
	"os"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

// W5 R31H: feed constraints from the real Policy Decide response into the
// Runtime admission check, rather than hand-filling PublicVolumeClaims.
func TestW5R31ActualPolicyDecisionToRuntime(t *testing.T) {
	raw, err := os.ReadFile(os.Getenv("R31_DECISION"))
	if err != nil { t.Fatal(err) }
	var out struct {
		Allow bool `json:"allow"`
		Constraints decision.Constraints `json:"constraints"`
	}
	if err := json.Unmarshal(raw, &out); err != nil { t.Fatal(err) }
	if !out.Allow || len(out.Constraints.PublicVolumeClaims) != 1 || out.Constraints.PublicVolumeClaims[0] != "models" {
		t.Fatalf("unexpected real decision: %s", raw)
	}
	spec := r31PublicSpec()
	// Bind the test Pod to the real decision's Home claim.
	homeClaim := out.Constraints.HomeClaim
	if homeClaim == "" { homeClaim = out.Constraints.VolumeClaims[0] }
	spec["volumes"].([]any)[0].(map[string]any)["persistentVolumeClaim"].(map[string]any)["claimName"] = homeClaim
	containerOf(spec)["volumeMounts"].([]any)[0].(map[string]any)["mountPath"] = "/home/user"
	if got := StaticViolations(parsePod(t, spec), out.Constraints); len(got) != 0 {
		t.Fatalf("real Policy approved public read-only claim rejected: %v", got)
	}
	// Remove the server approval while keeping the general legacy list: must be rejected.
	bad := out.Constraints
	bad.PublicVolumeClaims = nil
	bad.VolumeClaims = append(bad.VolumeClaims, "models")
	if got := rules(StaticViolations(parsePod(t, spec), bad)); !got[RuleVolumeClaim] {
		t.Fatalf("legacy general allowlist without server approval was accepted: %v", got)
	}
	// Write access to the public claim must be rejected even with approval.
	writeSpec := r31PublicSpec()
	writeSpec["volumes"].([]any)[1].(map[string]any)["persistentVolumeClaim"].(map[string]any)["readOnly"] = false
	if got := rules(StaticViolations(parsePod(t, writeSpec), out.Constraints)); !got[RuleVolumeClaim] {
		t.Fatalf("writable public claim accepted: %v", got)
	}
}
