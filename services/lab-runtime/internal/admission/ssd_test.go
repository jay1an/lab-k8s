package admission

import (
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

const ssdOwner = "77777777-7777-4777-8777-777777777777"

func ssdWorkload(t *testing.T, claim string, mutate func(podLabels map[string]any, spec map[string]any, ctr map[string]any)) *Workload {
	t.Helper()
	container := map[string]any{
		"name": "dev", "image": "workspace@sha256:0000000000000000000000000000000000000000000000000000000000000000",
		"resources": map[string]any{
			"requests": map[string]any{"cpu": "1", "memory": "1Gi"},
			"limits":   map[string]any{"cpu": "1", "memory": "1Gi"},
		},
		"securityContext": map[string]any{
			"runAsNonRoot": true, "runAsUser": int64(10001), "runAsGroup": int64(10001),
			"allowPrivilegeEscalation": false, "privileged": false, "readOnlyRootFilesystem": true,
			"capabilities":   map[string]any{"drop": []any{"ALL"}},
			"seccompProfile": map[string]any{"type": "RuntimeDefault"},
		},
	}
	podLabels := map[string]any{"lab.example/owner-id": ssdOwner, "app": "coder-workspace", "lab.example/workspace-id": "11111111-1111-4111-8111-111111111111"}
	spec := map[string]any{
		"automountServiceAccountToken": false,
		"nodeSelector":                 map[string]any{"lab.example/role": "compute"},
		"securityContext":              map[string]any{"runAsNonRoot": true, "runAsUser": int64(10001), "runAsGroup": int64(10001), "fsGroup": int64(10001)},
		"volumes": []any{
			map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-claim"}},
			map[string]any{"name": "ssd", "persistentVolumeClaim": map[string]any{"claimName": claim}},
		},
		"containers": []any{container},
	}
	if mutate != nil {
		mutate(podLabels, spec, container)
	}
	obj := map[string]any{
		"apiVersion": "apps/v1", "kind": "Deployment",
		"metadata": map[string]any{"name": "ws", "namespace": "coder-u-" + ssdOwner},
		"spec": map[string]any{"template": map[string]any{
			"metadata": map[string]any{"labels": podLabels},
			"spec":     spec,
		}},
	}
	w, err := Parse("Deployment", obj)
	if err != nil {
		t.Fatal(err)
	}
	return w
}

func ssdConstraints() decision.Constraints {
	return decision.Constraints{
		VolumeClaims: []string{"home-claim"},
		SSD: &decision.SSDMount{OwnerID: ssdOwner, Claim: "ssd-claim", PV: "ssd-pv",
			UID: 10001, GID: 10001, Ready: true},
	}
}

func TestSSDOwnerMountAndIdentity(t *testing.T) {
	valid := ssdWorkload(t, "ssd-claim", nil)
	if violations := StaticViolations(valid, ssdConstraints()); len(violations) > 0 {
		t.Fatalf("the owner's ready SSD with matching identity must pass: %v", violations)
	}

	// Two workspaces of the same owner share one claim and both pass.
	second := ssdWorkload(t, "ssd-claim", nil)
	if violations := StaticViolations(second, ssdConstraints()); len(violations) > 0 {
		t.Fatalf("a second workspace of the same owner must pass: %v", violations)
	}
}

func TestSSDRejectsWrongOwnerClaimIdentityAndVolumes(t *testing.T) {
	cases := map[string]struct {
		workload *Workload
		cons     decision.Constraints
	}{
		"wrong_owner": {ssdWorkload(t, "ssd-claim", nil), func() decision.Constraints {
			c := ssdConstraints()
			c.SSD.OwnerID = "88888888-8888-4888-8888-888888888888"
			return c
		}()},
		"foreign_claim": {ssdWorkload(t, "other-claim", nil), ssdConstraints()},
		"not_ready": {ssdWorkload(t, "ssd-claim", nil), func() decision.Constraints {
			c := ssdConstraints()
			c.SSD.Ready = false
			return c
		}()},
		"inline_nfs": {ssdWorkload(t, "ssd-claim", func(_ map[string]any, spec map[string]any, _ map[string]any) {
			spec["volumes"] = append(spec["volumes"].([]any), map[string]any{"name": "raw", "nfs": map[string]any{"server": "10.0.0.9", "path": "/x"}})
		}), ssdConstraints()},
		"host_path": {ssdWorkload(t, "ssd-claim", func(_ map[string]any, spec map[string]any, _ map[string]any) {
			spec["volumes"] = append(spec["volumes"].([]any), map[string]any{"name": "host", "hostPath": map[string]any{"path": "/var/lib"}})
		}), ssdConstraints()},
		"wrong_uid": {ssdWorkload(t, "ssd-claim", func(_ map[string]any, _ map[string]any, ctr map[string]any) {
			ctr["securityContext"].(map[string]any)["runAsUser"] = int64(10002)
		}), ssdConstraints()},
		"missing_context": {ssdWorkload(t, "ssd-claim", func(_ map[string]any, _ map[string]any, ctr map[string]any) {
			delete(ctr, "securityContext")
		}), ssdConstraints()},
		"extra_group": {ssdWorkload(t, "ssd-claim", func(_ map[string]any, _ map[string]any, ctr map[string]any) {
			ctr["securityContext"].(map[string]any)["supplementalGroups"] = []any{int64(10001), int64(20000)}
		}), ssdConstraints()},
	}
	for name, tc := range cases {
		if violations := StaticViolations(tc.workload, tc.cons); len(violations) == 0 {
			t.Fatalf("%s must be rejected", name)
		}
	}
}

func TestCPUWorkspaceWithoutSSDRemainsCompatible(t *testing.T) {
	w := ssdWorkload(t, "home-claim", func(_ map[string]any, spec map[string]any, _ map[string]any) {
		spec["volumes"] = []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-claim"}}}
	})
	cons := decision.Constraints{VolumeClaims: []string{"home-claim"}}
	if violations := StaticViolations(w, cons); len(violations) > 0 {
		t.Fatalf("a CPU workspace without SSD must stay compatible: %v", violations)
	}
}
