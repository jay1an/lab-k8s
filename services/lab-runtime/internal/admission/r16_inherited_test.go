package admission

import "testing"

func TestCoordinatorR16SSDInheritsRegisteredPodIdentity(t *testing.T) {
	w := ssdWorkload(t, "ssd-claim", func(_ map[string]any, _ map[string]any, ctr map[string]any) {
		sc := ctr["securityContext"].(map[string]any)
		delete(sc, "runAsUser")
		delete(sc, "runAsGroup")
		delete(sc, "runAsNonRoot")
	})
	if violations := StaticViolations(w, ssdConstraints()); len(violations) > 0 {
		t.Fatalf("registered Pod identity must be inherited when the container does not override it: %v", violations)
	}
}

func TestSSDRejectsInitAndEphemeralOverrides(t *testing.T) {
	for name, mutate := range map[string]func(spec map[string]any){
		"init": func(spec map[string]any) {
			spec["initContainers"] = []any{map[string]any{
				"name": "init", "image": "busybox@sha256:0000000000000000000000000000000000000000000000000000000000000000",
				"securityContext": map[string]any{
					"runAsNonRoot": true, "runAsUser": int64(99999), "runAsGroup": int64(10001),
					"allowPrivilegeEscalation": false, "privileged": false, "readOnlyRootFilesystem": true,
					"capabilities": map[string]any{"drop": []any{"ALL"}},
				},
			}}
		},
		"ephemeral": func(spec map[string]any) {
			spec["ephemeralContainers"] = []any{map[string]any{
				"name": "debug", "image": "busybox@sha256:0000000000000000000000000000000000000000000000000000000000000000",
				"securityContext": map[string]any{
					"runAsNonRoot": true, "runAsUser": int64(99999), "runAsGroup": int64(10001),
					"allowPrivilegeEscalation": false, "privileged": false, "readOnlyRootFilesystem": true,
					"capabilities": map[string]any{"drop": []any{"ALL"}},
				},
			}}
		},
	} {
		w := ssdWorkload(t, "ssd-claim", func(_ map[string]any, spec map[string]any, _ map[string]any) { mutate(spec) })
		if violations := StaticViolations(w, ssdConstraints()); len(violations) == 0 {
			t.Fatalf("%s container identity override must be rejected", name)
		}
	}
}

func TestSSDRejectsMissingFinalIdentity(t *testing.T) {
	w := ssdWorkload(t, "ssd-claim", func(_ map[string]any, spec map[string]any, ctr map[string]any) {
		sc := ctr["securityContext"].(map[string]any)
		delete(sc, "runAsUser")
		delete(sc, "runAsGroup")
		delete(sc, "runAsNonRoot")
		delete(spec, "securityContext")
	})
	if violations := StaticViolations(w, ssdConstraints()); len(violations) == 0 {
		t.Fatal("a missing final identity must be rejected")
	}
}
