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
		"pods": "5", "requests.cpu": "24050m", "limits.cpu": "24250m",
		"requests.memory": "103146323968", "limits.memory": "103347650560",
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
