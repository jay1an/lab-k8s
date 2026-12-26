package model

import "testing"

func TestTierCapacityCountsOnlyVerifiedWholeCards(t *testing.T) {
	zero, two := 0, 2
	gpu := GPUType{Tier: "standard", WholeCard: true, Schedulable: true,
		CapacityKnown: true, NodeSelectorsVerified: true, Total: &two, Available: &zero}
	premium, unverified, disabled, fractional := gpu, gpu, gpu, gpu
	premium.Tier = "premium"
	unverified.NodeSelectorsVerified = false
	disabled.Schedulable = false
	fractional.WholeCard = false
	catalog := []GPUType{gpu, gpu, premium, unverified, disabled, fractional}
	c := CapacityForTier(catalog, "standard")
	if !c.CapacityKnown || c.UsableTypes != 2 || c.RegisteredTypes != 5 || *c.Total != 4 || *c.Available != 0 {
		t.Fatalf("wrong capacity %+v", c)
	}
	// An incomplete observation must not become a misleading partial total.
	invalid, missing, bad := gpu, gpu, gpu
	invalid.CapacityKnown = false
	missing.Total = nil
	bad.Total = &zero
	bad.Available = &two
	for _, g := range []GPUType{invalid, missing, bad} {
		summary := CapacityForTier(append(catalog, g), "standard")
		if summary.CapacityKnown || summary.Total != nil || summary.Available != nil {
			t.Fatal("partial count")
		}
	}
	if CapacityForTier(nil, "standard").CapacityKnown {
		t.Fatal("no catalog")
	}
}
