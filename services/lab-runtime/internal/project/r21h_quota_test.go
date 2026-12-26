package project

import (
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func TestLonghornHomeGetsManagementInitOverhead(t *testing.T) {
	base := desired.User{UserID: "11111111-1111-4111-8111-111111111111", Status: "active", Tier: "basic",
		Quota: desired.Quota{CPUMillicores: 0, MemoryBytes: 0, Pods: 0}}
	longhorn := base
	longhorn.Home = desired.Home{BackendKind: "longhorn", Claim: "home-x", Requested: 1 << 30}
	objects := UserObjects(&desired.State{}, longhorn)
	for _, object := range objects {
		if object.Resource.Plural != "resourcequotas" {
			continue
		}
		hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
		if hard["pods"] != "1" || hard["requests.cpu"] != "100m" || hard["requests.memory"] != "134217728" || hard["limits.cpu"] != hard["requests.cpu"] || hard["limits.memory"] != hard["requests.memory"] {
			t.Fatalf("Longhorn init overhead missing: %+v", hard)
		}
	}
	objects = UserObjects(&desired.State{}, base)
	for _, object := range objects {
		if object.Resource.Plural == "resourcequotas" {
			hard := object.Body["spec"].(map[string]any)["hard"].(map[string]any)
			if hard["pods"] != "0" || hard["requests.cpu"] != "0" {
				t.Fatalf("non-Longhorn user must keep zero workspace quota: %+v", hard)
			}
		}
	}
}
