package model

// TierCapacity describes the whole-card inventory used for applications.
// Total is a physical upper bound, Available is only for scheduling now.
// Any incomplete eligible observation keeps both counts unknown.
type TierCapacity struct {
	RegisteredTypes int  `json:"registered_types"`
	UsableTypes     int  `json:"usable_types"`
	CapacityKnown   bool `json:"capacity_known"`
	Total           *int `json:"total"`
	Available       *int `json:"available"`
}

func CapacityForTier(items []GPUType, tier string) TierCapacity {
	var summary TierCapacity
	var total, available int
	complete := true
	for _, g := range items {
		if g.Tier != tier {
			continue
		}
		summary.RegisteredTypes++
		if !g.Schedulable || !g.WholeCard || !g.NodeSelectorsVerified {
			continue
		}
		summary.UsableTypes++
		if !g.CapacityKnown || g.Total == nil || g.Available == nil || *g.Total < 0 ||
			*g.Available < 0 || *g.Available > *g.Total {
			complete = false
			continue
		}
		total += *g.Total
		available += *g.Available
	}
	if complete && summary.UsableTypes > 0 {
		summary.CapacityKnown = true
		summary.Total = &total
		summary.Available = &available
	}
	return summary
}
