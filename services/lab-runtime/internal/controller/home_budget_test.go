package controller

import (
	"testing"

	"lab.internal/resource-accounting"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// The namespace can exist before a student has any entitlement. The floor
// enforced by LimitRange must fit in the management slot on its own.
func TestHomeInitializationFitsWithoutWorkspaceEntitlement(t *testing.T) {
	const image = "lab.local/home-init@sha256:0000000000000000000000000000000000000000000000000000000000000000"
	task := &policy.HomeTask{TaskID: "task-1", CoderUserID: testUser, Namespace: testNS, QuotaBytes: 1 << 30, Attempt: 2, LeaseID: "lease-2"}
	claim := policy.HomeClaimFor(testUser)
	_, pod := HomeInitPodObject(image, task, claim, "pvc-uid", testNS, 10001, 10001)
	want, ok := podUsage(pod)
	if !ok || want.Requests.CPU == 0 || want.Requests.Memory == 0 {
		t.Fatal("cannot read actual initializer")
	}
	user := desired.User{UserID: testUser, Status: desired.StatusActive, Tier: desired.TierBasic,
		Home:  desired.Home{Claim: claim, BackendKind: "longhorn", Requested: 1 << 30},
		Quota: desired.Quota{HomeStorageBytes: 1 << 30}}
	var hard, minimum map[string]any
	for _, obj := range project.UserObjects(&desired.State{}, user) {
		spec := nestedMap(obj.Body, "spec")
		switch obj.Resource.Plural {
		case "resourcequotas":
			hard = nestedMap(spec, "hard")
		case "limitranges":
			minimum = nestedMap(asSlice(spec["limits"])[0].(map[string]any), "min")
		}
	}
	if hard["pods"] != "1" || hard["requests.nvidia.com/gpu"] != "0" || hard["persistentvolumeclaims"] != "1" {
		t.Fatalf("unexpected management slot: %v", hard)
	}
	for name, values := range map[string]accounting.Values{"requests.": want.Requests, "limits.": want.Limits} {
		cpu, cpuOK := accounting.MilliCPU(stringValue(hard[name+"cpu"]))
		ram, ramOK := accounting.Bytes(stringValue(hard[name+"memory"]))
		if !cpuOK || !ramOK || cpu != values.CPU || ram != values.Memory {
			t.Errorf("%s slot %dm/%d B, initializer %dm/%d B", name, cpu, ram, values.CPU, values.Memory)
		}
	}
	minCPU, okCPU := accounting.MilliCPU(stringValue(minimum["cpu"]))
	minRAM, okRAM := accounting.Bytes(stringValue(minimum["memory"]))
	if !okCPU || !okRAM || want.Requests.CPU < minCPU || want.Requests.Memory < minRAM {
		t.Fatal("initializer below namespace minimum")
	}
}
