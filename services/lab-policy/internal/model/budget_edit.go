package model

import "math"

// BudgetEdit contains only submitted fields. In particular, a key with a null
// value clears a nullable limit, while an absent key keeps its current value.
type BudgetEdit map[string]*int64

func (edit BudgetEdit) Apply(before Budget) (Budget, error) {
	after := before
	for field, value := range edit {
		if value != nil && *value < 0 {
			return Budget{}, NewError(CodeValidationFailed, "negative account limit")
		}
		switch field {
		case "cpu_millicores":
			after.CPUMillicores = value
		case "memory_bytes":
			after.MemoryBytes = value
		case "scratch_bytes":
			after.ScratchBytes = value
		case "home_bytes":
			after.HomeBytes = value
		case "gpu_standard", "gpu_premium", "max_workspaces":
			// These three counters use PostgreSQL integer, not bigint.
			var count *int
			if value != nil {
				if *value > math.MaxInt32 {
					return Budget{}, NewError(CodeValidationFailed, "account limit too large")
				}
				n := int(*value)
				count = &n
			}
			switch field {
			case "gpu_standard":
				after.GPUStandard = count
			case "gpu_premium":
				after.GPUPremium = count
			case "max_workspaces":
				after.MaxWorkspaces = count
			}
		default:
			return Budget{}, NewError(CodeValidationFailed, "unknown account limit")
		}
	}
	return after, nil
}
