package project

import (
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func TestR50ExchangeQuotaAndAnnotations(t *testing.T) {
	st := state()
	st.Users[0].Exchange = &desired.Exchange{StorageID: "11111111111111111111111111111111", Claim: "exchange-11111111111111111111111111111111",
		PosixUID: 31011, CapacityBytes: desired.ExchangeCapacityBytes, Generation: 1, Phase: "pending"}
	objects := UserObjects(st, st.Users[0])
	quota := objects[1].Body["spec"].(map[string]any)["hard"].(map[string]any)
	for key, want := range map[string]string{
		"pods": "5", "requests.cpu": "24100m", "limits.cpu": "24250m",
		"requests.memory": "103213432832", "limits.memory": "103347650560",
		"requests.ephemeral-storage": "201326592", "limits.ephemeral-storage": "1207959552",
		"persistentvolumeclaims": "1", "requests.storage": "10737418240",
	} {
		if got := quota[key]; got != want {
			t.Errorf("%s=%v want %s", key, got, want)
		}
	}
	annotations := objects[0].Body["metadata"].(map[string]any)["annotations"].(map[string]any)
	if annotations[ExchangeClaimAnno] != "exchange-11111111111111111111111111111111" ||
		annotations[ExchangePhaseAnno] != "pending" || annotations[ExchangeGenerationAnno] != "1" {
		t.Fatalf("annotations=%v", annotations)
	}
	// The exchange PVC is produced by the storage worker, never by W3 projection.
	for _, obj := range objects {
		if obj.Resource.Plural == "persistentvolumeclaims" && obj.Name == annotations[ExchangeClaimAnno] {
			t.Fatal("W3 must not project the exchange PVC")
		}
	}
}

func TestR50ExchangeManagementBudgetLimitRangeAndPhases(t *testing.T) {
	for _, phase := range []string{"pending", "ready"} {
		t.Run(phase, func(t *testing.T) {
			st := state()
			st.Users[0].Exchange = &desired.Exchange{StorageID: "11111111111111111111111111111111", Claim: "exchange-11111111111111111111111111111111",
				PosixUID: 31011, CapacityBytes: desired.ExchangeCapacityBytes, Generation: 1, Phase: phase}
			objects := UserObjects(st, st.Users[0])
			quota := objects[1].Body["spec"].(map[string]any)["hard"].(map[string]any)
			limit := map[string]string{"pending": "24250m", "ready": "25000m"}[phase]
			if quota["pods"] != "5" || quota["requests.cpu"] != "24100m" || quota["limits.cpu"] != limit ||
				quota["requests.memory"] != "103213432832" || quota["limits.memory"] != "103347650560" {
				t.Fatalf("quota must keep the full workspace budget plus one 100m/128Mi management slot: %v", quota)
			}
			// The management slot is shared by bootstrap and DAV; only one may
			// exist at a time, so bootstrap must be cleaned before DAV starts.
			if quota["pods"] != "5" {
				t.Fatalf("expected exactly one management pod slot, got %v", quota["pods"])
			}
			lr := objects[2].Body["spec"].(map[string]any)["limits"].([]any)[0].(map[string]any)["min"].(map[string]any)
			if lr["cpu"] != "100m" || lr["memory"] != "128Mi" {
				t.Fatalf("LimitRange minimum changed: %v", lr)
			}
		})
	}
	// Without an exchange binding the existing Home/GPU/workspace quota is unchanged.
	st := state()
	quota := UserObjects(st, st.Users[0])[1].Body["spec"].(map[string]any)["hard"].(map[string]any)
	if quota["pods"] != "4" || quota["requests.cpu"] != "24000m" || quota["limits.cpu"] != "24000m" ||
		quota["requests.memory"] != "103079215104" || quota["limits.memory"] != "103079215104" {
		t.Fatalf("legacy quota changed without exchange: %v", quota)
	}
	if _, ok := quota["requests.ephemeral-storage"]; ok {
		t.Fatalf("legacy quota gained exchange ephemeral budget: %v", quota)
	}
}
