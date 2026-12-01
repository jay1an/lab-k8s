package admission

import (
	"regexp"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
)

func baseSpec() map[string]any {
	return map[string]any{
		"automountServiceAccountToken": false,
		"serviceAccountName":           "default",
		"securityContext": map[string]any{
			"runAsNonRoot":   true,
			"seccompProfile": map[string]any{"type": "RuntimeDefault"},
		},
		"nodeSelector": map[string]any{"lab.example/role": "compute"},
		"containers": []any{map[string]any{
			"name":  "dev",
			"image": "workspace@sha256:0000",
			"securityContext": map[string]any{
				"allowPrivilegeEscalation": false,
				"readOnlyRootFilesystem":   true,
				"runAsNonRoot":             true,
				"runAsUser":                10001,
				"seccompProfile":           map[string]any{"type": "RuntimeDefault"},
				"capabilities":             map[string]any{"drop": []any{"ALL"}},
			},
			"resources": map[string]any{
				"requests": map[string]any{"cpu": "4", "memory": "16Gi"},
				"limits":   map[string]any{"cpu": "4", "memory": "16Gi"},
			},
		}},
	}
}

func gpuSpec() map[string]any {
	spec := baseSpec()
	spec["nodeSelector"] = map[string]any{
		"lab.example/role":      "compute",
		"lab.example/pool":      "gpu-standard",
		"lab.example/gpu-model": "Tesla-T4",
	}
	spec["runtimeClassName"] = "nvidia"
	spec["tolerations"] = []any{map[string]any{
		"key": "lab.example/pool", "operator": "Equal", "value": "gpu-standard", "effect": "NoSchedule",
	}}
	container := spec["containers"].([]any)[0].(map[string]any)
	container["resources"] = map[string]any{
		"requests": map[string]any{"cpu": "4", "memory": "16Gi"},
		"limits":   map[string]any{"cpu": "4", "memory": "16Gi", "nvidia.com/gpu": "1"},
	}
	return spec
}

func parsePod(t *testing.T, spec map[string]any) *Workload {
	t.Helper()
	obj := map[string]any{
		"apiVersion": "v1",
		"kind":       "Pod",
		"metadata": map[string]any{
			"name":      "ws",
			"namespace": "coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
		},
		"spec": spec,
	}
	w, err := Parse("Pod", obj)
	if err != nil {
		t.Fatalf("parse: %v", err)
	}
	return w
}

func containerOf(spec map[string]any) map[string]any {
	return spec["containers"].([]any)[0].(map[string]any)
}

func securityOf(spec map[string]any) map[string]any {
	return containerOf(spec)["securityContext"].(map[string]any)
}

func rules(violations []Violation) map[string]bool {
	out := map[string]bool{}
	for _, v := range violations {
		out[v.Rule] = true
	}
	return out
}

func TestValidCPUWorkloadPasses(t *testing.T) {
	if violations := StaticViolations(parsePod(t, baseSpec()), decision.Constraints{}); len(violations) > 0 {
		t.Fatalf("unexpected violations: %v", violations)
	}
}

func TestValidGPUWorkloadPasses(t *testing.T) {
	violations := StaticViolations(parsePod(t, gpuSpec()), decision.Constraints{
		GPUModels: []string{"Tesla-T4"}, Pools: []string{"gpu-standard"}, MaxGPU: 1,
	})
	if len(violations) > 0 {
		t.Fatalf("unexpected violations: %v", violations)
	}
}

func TestSecurityRules(t *testing.T) {
	cases := []struct {
		name   string
		mutate func(map[string]any)
		want   string
	}{
		{"nodeName bypass", func(s map[string]any) { s["nodeName"] = "lab-t4-01" }, RuleNodeName},
		{"node affinity on metadata.name", func(s map[string]any) {
			s["affinity"] = map[string]any{"nodeAffinity": map[string]any{
				"requiredDuringSchedulingIgnoredDuringExecution": map[string]any{"nodeSelectorTerms": []any{
					map[string]any{"matchFields": []any{map[string]any{"key": "metadata.name", "operator": "In", "values": []any{"lab-t4-01"}}}},
				}},
			}}
		}, RuleNodeName},
		{"affinity selects management", func(s map[string]any) {
			s["affinity"] = map[string]any{"nodeAffinity": map[string]any{
				"requiredDuringSchedulingIgnoredDuringExecution": map[string]any{"nodeSelectorTerms": []any{
					map[string]any{"matchExpressions": []any{map[string]any{"key": "lab.example/role", "operator": "In", "values": []any{"management"}}}},
				}},
			}}
		}, RuleNodeSelector},
		{"hostNetwork", func(s map[string]any) { s["hostNetwork"] = true }, RuleHostAccess},
		{"hostPID", func(s map[string]any) { s["hostPID"] = true }, RuleHostAccess},
		{"hostIPC", func(s map[string]any) { s["hostIPC"] = true }, RuleHostAccess},
		{"shared process namespace", func(s map[string]any) { s["shareProcessNamespace"] = true }, RuleHostAccess},
		{"sysctls", func(s map[string]any) {
			s["securityContext"].(map[string]any)["sysctls"] = []any{map[string]any{"name": "net.ipv4.ip_forward", "value": "1"}}
		}, RulePrivilegedSysctl},
		{"token automount", func(s map[string]any) { s["automountServiceAccountToken"] = true }, RuleServiceAccount},
		{"kube service account", func(s map[string]any) { s["serviceAccountName"] = "coder" }, RuleServiceAccount},
		{"priority class", func(s map[string]any) { s["priorityClassName"] = "system-node-critical" }, RuleServiceAccount},
		{"privileged", func(s map[string]any) { securityOf(s)["privileged"] = true }, RulePrivileged},
		{"privilege escalation", func(s map[string]any) { securityOf(s)["allowPrivilegeEscalation"] = true }, RulePrivileged},
		{"writable root", func(s map[string]any) { securityOf(s)["readOnlyRootFilesystem"] = false }, RuleReadOnlyRoot},
		{"uid 0", func(s map[string]any) { securityOf(s)["runAsUser"] = 0 }, RuleNonRoot},
		{"capability add", func(s map[string]any) {
			securityOf(s)["capabilities"] = map[string]any{"drop": []any{"ALL"}, "add": []any{"SYS_ADMIN"}}
		}, RuleCapabilities},
		{"capabilities not dropped", func(s map[string]any) {
			securityOf(s)["capabilities"] = map[string]any{"drop": []any{"NET_RAW"}}
		}, RuleCapabilities},
		{"seccomp unconfined", func(s map[string]any) {
			securityOf(s)["seccompProfile"] = map[string]any{"type": "Unconfined"}
			s["securityContext"].(map[string]any)["seccompProfile"] = map[string]any{"type": "Unconfined"}
		}, RuleSeccomp},
		{"host port", func(s map[string]any) {
			containerOf(s)["ports"] = []any{map[string]any{"containerPort": 2222, "hostPort": 2222}}
		}, RuleHostPort},
		{"host path", func(s map[string]any) {
			s["volumes"] = []any{map[string]any{"name": "docker", "hostPath": map[string]any{"path": "/var/run/docker.sock"}}}
		}, RuleVolumeType},
		{"nfs volume", func(s map[string]any) {
			s["volumes"] = []any{map[string]any{"name": "nas", "nfs": map[string]any{"server": "10.0.0.179", "path": "/exports"}}}
		}, RuleVolumeType},
		{"wildcard toleration", func(s map[string]any) {
			s["tolerations"] = []any{map[string]any{"operator": "Exists"}}
		}, RuleTolerations},
		{"control plane toleration", func(s map[string]any) {
			s["tolerations"] = []any{map[string]any{
				"key": "node-role.kubernetes.io/control-plane", "operator": "Exists", "effect": "NoSchedule",
			}}
		}, RuleTolerations},
		{"missing compute role", func(s map[string]any) { s["nodeSelector"] = map[string]any{} }, RuleNodeSelector},
		{"management node", func(s map[string]any) {
			s["nodeSelector"] = map[string]any{"lab.example/role": "management"}
		}, RuleNodeSelector},
		{"cpu workspace pinning a gpu model", func(s map[string]any) {
			s["nodeSelector"] = map[string]any{"lab.example/role": "compute", "lab.example/gpu-model": "Tesla-T4"}
		}, RulePool},
		{"cpu workspace on nvidia runtime", func(s map[string]any) { s["runtimeClassName"] = "nvidia" }, RuleRuntimeClass},
		{"gpu without model", func(s map[string]any) {
			containerOf(s)["resources"].(map[string]any)["limits"] = map[string]any{"cpu": "4", "memory": "16Gi", "nvidia.com/gpu": "1"}
			s["nodeSelector"] = map[string]any{"lab.example/role": "compute"}
			s["runtimeClassName"] = "nvidia"
		}, RuleNodeSelector},
		{"gpu without nvidia runtime", func(s map[string]any) {
			delete(s, "runtimeClassName")
			containerOf(s)["resources"].(map[string]any)["limits"] = map[string]any{"cpu": "4", "memory": "16Gi", "nvidia.com/gpu": "1"}
		}, RuleRuntimeClass},
		{"fractional gpu", func(s map[string]any) {
			containerOf(s)["resources"].(map[string]any)["limits"] = map[string]any{"cpu": "4", "memory": "16Gi", "nvidia.com/gpu": "0.5"}
		}, RuleFractionalGPU},
		{"unexpected extended resource", func(s map[string]any) {
			containerOf(s)["resources"].(map[string]any)["limits"] = map[string]any{
				"cpu": "4", "memory": "16Gi", "nvidia.com/mig-1g.5gb": "1",
			}
		}, RuleUnknownResources},
		{"requests above limits", func(s map[string]any) {
			containerOf(s)["resources"] = map[string]any{
				"requests": map[string]any{"cpu": "8", "memory": "16Gi"},
				"limits":   map[string]any{"cpu": "4", "memory": "16Gi"},
			}
		}, RuleResources},
		{"volume devices", func(s map[string]any) {
			containerOf(s)["volumeDevices"] = []any{map[string]any{"name": "disk", "devicePath": "/dev/xvda"}}
		}, RulePrivileged},
		{"no containers", func(s map[string]any) { s["containers"] = []any{} }, RuleResources},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			spec := baseSpec()
			tc.mutate(spec)
			got := rules(StaticViolations(parsePod(t, spec), decision.Constraints{}))
			if !got[tc.want] {
				t.Fatalf("want rule %s, got %v", tc.want, got)
			}
		})
	}
}

func TestConstraintDependentRules(t *testing.T) {
	// A PVC that the backend did not bind to this workspace is rejected only
	// once the backend constraints are known.
	spec := baseSpec()
	spec["volumes"] = []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-bob"}}}
	workload := parsePod(t, spec)
	if got := StaticViolations(workload, decision.Constraints{}); len(got) != 0 {
		t.Fatalf("without constraints the claim is not yet checked: %v", got)
	}
	got := rules(StaticViolations(workload, decision.Constraints{VolumeClaims: []string{"home-alice"}}))
	if !got[RuleVolumeClaim] {
		t.Fatal("a claim bound to another user must be rejected")
	}

	// Storage classes are an approval artefact as well.
	scratch := baseSpec()
	scratch["volumes"] = []any{map[string]any{"name": "scratch", "ephemeral": map[string]any{
		"volumeClaimTemplate": map[string]any{"spec": map[string]any{
			"storageClassName": "longhorn", "accessModes": []any{"ReadWriteOnce"},
			"resources": map[string]any{"requests": map[string]any{"storage": "50Gi"}},
		}},
	}}}
	if got := rules(StaticViolations(parsePod(t, scratch), decision.Constraints{StorageClasses: []string{"scratch-local"}})); !got[RuleStorageClass] {
		t.Fatal("an unapproved scratch storage class must be rejected")
	}
	if got := rules(StaticViolations(parsePod(t, scratch), decision.Constraints{StorageClasses: []string{"longhorn"}})); got[RuleStorageClass] {
		t.Fatal("an approved storage class must be accepted")
	}

	// Scratch size is capped by the backend.
	if got := rules(StaticViolations(parsePod(t, scratch), decision.Constraints{
		StorageClasses: []string{"longhorn"}, ScratchMaxBytes: 1 << 20,
	})); !got[RulePodBudget] {
		t.Fatal("a scratch request above the authorised size must be rejected")
	}

	// Pod budget comes from the backend decision.
	over := parsePod(t, baseSpec())
	got = rules(StaticViolations(over, decision.Constraints{MaxCPU: 2000}))
	if !got[RulePodBudget] {
		t.Fatal("a pod above the authorised CPU must be rejected")
	}
}

func TestReplicaStrategyAndOwnerRules(t *testing.T) {
	obj := map[string]any{
		"apiVersion": "apps/v1",
		"kind":       "Deployment",
		"metadata":   map[string]any{"name": "ws", "namespace": "coder-u-x"},
		"spec": map[string]any{
			"replicas": 2,
			"strategy": map[string]any{"type": "RollingUpdate", "rollingUpdate": map[string]any{"maxSurge": "1"}},
			"template": map[string]any{"metadata": map[string]any{"labels": map[string]any{}}, "spec": baseSpec()},
		},
	}
	w, err := Parse("Deployment", obj)
	if err != nil {
		t.Fatalf("parse: %v", err)
	}
	got := rules(StaticViolations(w, decision.Constraints{}))
	if !got[RuleReplicaStrategy] {
		t.Fatalf("replicas=2 with a surging rollout must be rejected: %v", got)
	}

	obj["spec"].(map[string]any)["replicas"] = 1
	obj["spec"].(map[string]any)["strategy"] = map[string]any{"type": "Recreate"}
	w, _ = Parse("Deployment", obj)
	if got := StaticViolations(w, decision.Constraints{}); len(got) != 0 {
		t.Fatalf("a Recreate deployment with one replica is valid: %v", got)
	}
}

func TestTotalsAccountForInitContainers(t *testing.T) {
	spec := baseSpec()
	spec["initContainers"] = []any{map[string]any{
		"name": "prepare",
		"securityContext": map[string]any{
			"allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true,
			"runAsNonRoot": true, "capabilities": map[string]any{"drop": []any{"ALL"}},
			"seccompProfile": map[string]any{"type": "RuntimeDefault"},
		},
		"resources": map[string]any{
			"requests": map[string]any{"cpu": "8", "memory": "32Gi"},
			"limits":   map[string]any{"cpu": "8", "memory": "32Gi"},
		},
	}}
	totals, _, err := parsePod(t, spec).Totals()
	if err != nil {
		t.Fatalf("totals: %v", err)
	}
	if totals.RequestMilliCPU != 8000 {
		t.Fatalf("init container CPU must dominate the effective request, got %d", totals.RequestMilliCPU)
	}
}

func TestTotalsAddNativeSidecars(t *testing.T) {
	spec := baseSpec()
	sidecar := func(name, cpu string) map[string]any {
		return map[string]any{
			"name":          name,
			"restartPolicy": "Always",
			"securityContext": map[string]any{
				"allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true,
				"runAsNonRoot": true, "capabilities": map[string]any{"drop": []any{"ALL"}},
				"seccompProfile": map[string]any{"type": "RuntimeDefault"},
			},
			"resources": map[string]any{
				"requests": map[string]any{"cpu": cpu, "memory": "256Mi"},
				"limits":   map[string]any{"cpu": cpu, "memory": "256Mi"},
			},
		}
	}
	spec["initContainers"] = []any{sidecar("log-shipper", "250m"), sidecar("proxy", "250m")}
	totals, _, err := parsePod(t, spec).Totals()
	if err != nil {
		t.Fatalf("totals: %v", err)
	}
	// The app container asks for 4 CPUs; both sidecars keep running next to it.
	if totals.RequestMilliCPU != 4500 {
		t.Fatalf("sidecars must add to the app sum, got %dm", totals.RequestMilliCPU)
	}
}

func TestViolationMessagesNameTheField(t *testing.T) {
	spec := baseSpec()
	spec["nodeName"] = "lab-control-01"
	violations := StaticViolations(parsePod(t, spec), decision.Constraints{})
	if len(violations) != 1 {
		t.Fatalf("violations = %v", violations)
	}
	if matched, _ := regexp.MatchString(`spec\.nodeName`, violations[0].String()); !matched {
		t.Fatalf("message should name the field: %s", violations[0].String())
	}
}

func TestGPURequiresTrustedModelWhenStrict(t *testing.T) {
	workload := parsePod(t, gpuSpec())
	base := decision.Constraints{Strict: true, MaxCPU: 8000, MaxMemory: 32 << 30, MaxGPU: 4,
		GPUModels: []string{"tesla-t4-16gb"}, GPUTypeID: "tesla-t4-16gb", GPUCount: 1,
		GPUVisibleMemoryBytes: 16106127360, GPUWholeCard: true,
		GPUNodeSelector: map[string]string{"lab.example/gpu-model": "Tesla-T4"}}
	if violations := StaticViolations(workload, base); len(violations) > 0 {
		t.Fatalf("an authorised whole-card binding must pass: %v", violations)
	}
	missing := base
	missing.GPUTypeID = ""
	if violations := StaticViolations(workload, missing); len(violations) == 0 {
		t.Fatal("strict constraints without a type id must not mean all models")
	}
	// The cheap screen runs without strict constraints and must not block a GPU
	// pod before the backend has spoken.
	if violations := StaticViolations(workload, decision.Constraints{}); len(violations) > 0 {
		t.Fatalf("the cheap screen must defer the binding to the verdict: %v", violations)
	}
}

func TestGPURequiresTrustedR15Binding(t *testing.T) {
	workload := parsePod(t, gpuSpec())
	valid := decision.Constraints{
		Strict: true, MaxCPU: 8000, MaxMemory: 32 << 30, MaxGPU: 4,
		GPUModels: []string{"tesla-t4-16gb"}, GPUTypeID: "tesla-t4-16gb",
		GPUCount: 1, GPUVisibleMemoryBytes: 16106127360, GPUWholeCard: true,
		GPUNodeSelector: map[string]string{"lab.example/gpu-model": "Tesla-T4"},
	}
	if violations := StaticViolations(workload, valid); len(violations) > 0 {
		t.Fatalf("a complete trusted binding must pass: %v", violations)
	}
	for name, mutate := range map[string]func(*decision.Constraints){
		"missing type":     func(c *decision.Constraints) { c.GPUTypeID = "" },
		"missing memory":   func(c *decision.Constraints) { c.GPUVisibleMemoryBytes = 0 },
		"fractional":       func(c *decision.Constraints) { c.GPUWholeCard = false },
		"mixed node":       func(c *decision.Constraints) { c.GPUMixedCardNode = true },
		"missing selector": func(c *decision.Constraints) { c.GPUNodeSelector = nil },
		"wrong selector":   func(c *decision.Constraints) { c.GPUNodeSelector = map[string]string{"lab.example/gpu-model": "A100"} },
		"count mismatch":   func(c *decision.Constraints) { c.GPUCount = 2 },
	} {
		c := valid
		mutate(&c)
		if violations := StaticViolations(workload, c); len(violations) == 0 {
			t.Fatalf("%s must be rejected", name)
		}
	}

	cpu := parsePod(t, baseSpec())
	cpuConstraints := valid
	cpuConstraints.GPUTypeID, cpuConstraints.GPUNodeSelector, cpuConstraints.GPUCount = "", nil, 0
	if violations := StaticViolations(cpu, cpuConstraints); len(violations) > 0 {
		t.Fatalf("CPU workspaces must ignore the GPU binding: %v", violations)
	}
}

func TestPublicVolumeClaimsMustBeApprovedAndReadOnly(t *testing.T) {
	spec := baseSpec()
	spec["volumes"] = []any{
		map[string]any{"name": "models", "persistentVolumeClaim": map[string]any{"claimName": "models", "readOnly": true}},
		map[string]any{"name": "datasets", "persistentVolumeClaim": map[string]any{"claimName": "datasets", "readOnly": true}},
	}
	container := spec["containers"].([]any)[0].(map[string]any)
	container["volumeMounts"] = []any{
		map[string]any{"name": "models", "mountPath": "/models", "readOnly": true},
		map[string]any{"name": "datasets", "mountPath": "/datasets", "readOnly": true},
	}
	constraints := decision.Constraints{PublicVolumeClaims: []string{"models", "datasets"}}
	if got := StaticViolations(parsePod(t, spec), constraints); len(got) != 0 {
		t.Fatalf("approved read-only public claims rejected: %v", got)
	}
	container["volumeMounts"].([]any)[0].(map[string]any)["readOnly"] = false
	if got := rules(StaticViolations(parsePod(t, spec), constraints)); !got[RuleVolumeClaim] {
		t.Fatalf("writable public mount was not rejected: %v", got)
	}
	container["volumeMounts"].([]any)[0].(map[string]any)["readOnly"] = true
	spec["volumes"].([]any)[1].(map[string]any)["persistentVolumeClaim"].(map[string]any)["claimName"] = "lab-longhorn-backup"
	if got := rules(StaticViolations(parsePod(t, spec), constraints)); !got[RuleVolumeClaim] {
		t.Fatalf("unapproved backup claim was not rejected: %v", got)
	}
}
