package project

import (
	"reflect"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func TestHomeGraceReusesOneManagementSlot(t *testing.T) {
	u := state().Users[0]
	u.Quota = desired.Quota{CPUMillicores: 1000, MemoryBytes: 2 << 30, Pods: 1, Training: true, HomeStorageBytes: 1 << 30}
	u.Home = desired.Home{BackendKind: "longhorn", Ready: true, Initialized: true}
	u.Exchange = &desired.Exchange{CapacityBytes: 10 << 30, Phase: "ready"}
	hard := func() map[string]any { return quotaObject(u).Body["spec"].(map[string]any)["hard"].(map[string]any) }
	baseline := hard()
	u.Quota.HomeGrace = true
	ready := hard()
	for _, key := range []string{"pods", "requests.nvidia.com/gpu", "limits.nvidia.com/gpu", "persistentvolumeclaims", "requests.storage"} {
		if ready[key] != baseline[key] {
			t.Fatal("unexpected budget change", key)
		}
	}
	for k, v := range map[string]string{
		"pods": "4", "requests.cpu": "1200m", "limits.cpu": "1350m", "requests.memory": bytesQuantity(2304 << 20), "limits.memory": bytesQuantity(2432 << 20),
		"requests.ephemeral-storage": bytesQuantity(321 << 20), "limits.ephemeral-storage": bytesQuantity(2177 << 20),
	} {
		if ready[k] != v {
			t.Errorf("%s=%v want %s", k, ready[k], v)
		}
	}
	u.Home.Initialized = false
	if !reflect.DeepEqual(hard(), baseline) {
		t.Fatal("grace active before init")
	}
	u.Home.Initialized = true
	u.Home.Ready = false
	if !reflect.DeepEqual(hard(), baseline) {
		t.Fatal("grace active on unready Home")
	}
	u.Home.Ready = true
	u.Status = "suspended"
	if hard()["pods"] != "0" {
		t.Fatal("suspended")
	}
}
