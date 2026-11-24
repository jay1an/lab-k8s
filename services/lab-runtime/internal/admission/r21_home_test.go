package admission

import (
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

func homeClaimSpec(claim string) map[string]any {
	spec := baseSpec()
	spec["volumes"] = []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": claim}}}
	spec["securityContext"] = map[string]any{"runAsNonRoot": true, "runAsUser": int64(10001),
		"runAsGroup": int64(10001), "fsGroup": int64(10001)}
	container := spec["containers"].([]any)[0].(map[string]any)
	container["securityContext"] = map[string]any{
		"runAsNonRoot": true, "runAsUser": int64(10001), "runAsGroup": int64(10001),
		"allowPrivilegeEscalation": false, "privileged": false, "readOnlyRootFilesystem": true,
		"capabilities":   map[string]any{"drop": []any{"ALL"}},
		"seccompProfile": map[string]any{"type": "RuntimeDefault"},
	}
	return spec
}

func homeConstraints() decision.Constraints {
	return decision.Constraints{HomeClaim: "home-owner", HomeUID: 10001, HomeGID: 10001}
}

func TestLonghornHomeClaimAndIdentity(t *testing.T) {
	if violations := StaticViolations(parsePod(t, homeClaimSpec("home-owner")), homeConstraints()); len(violations) > 0 {
		t.Fatalf("the owner Home claim with the registered identity must pass: %v", violations)
	}
	cases := map[string]struct {
		claim  string
		mutate func(map[string]any)
	}{
		"missing_home":  {"other-claim", nil},
		"foreign_claim": {"home-other", nil},
		"wrong_uid": {"home-owner", func(spec map[string]any) {
			spec["securityContext"].(map[string]any)["runAsUser"] = int64(10002)
			ctr := spec["containers"].([]any)[0].(map[string]any)
			ctr["securityContext"].(map[string]any)["runAsUser"] = int64(10002)
		}},
	}
	for name, tc := range cases {
		spec := homeClaimSpec(tc.claim)
		if tc.mutate != nil {
			tc.mutate(spec)
		}
		if violations := StaticViolations(parsePod(t, spec), homeConstraints()); len(violations) == 0 {
			t.Fatalf("%s must be rejected", name)
		}
	}
}
