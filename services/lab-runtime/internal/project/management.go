package project

import (
	"strconv"

	"lab.internal/resource-accounting"
)

// Platform-only management Pods must always fit the per-container minimum.
// Keep their manifest, admission check and namespace budget in agreement.
const (
	minimumCPU    = 100
	minimumMemory = 128 << 20
	graceScratch  = 1 << 20

	davCPU            = 250
	DAVBurstMilliCPU  = 1000
	davMemory         = 256 << 20
	davScratchRequest = 64 << 20
	davScratchLimit   = 128 << 20
)

func mebibytes(bytes int64) string { return strconv.FormatInt(bytes>>20, 10) + "Mi" }

// ContainerMinimum returns a new map for each Kubernetes resource field.
func ContainerMinimum() map[string]any {
	return map[string]any{"cpu": milliCPU(minimumCPU), "memory": mebibytes(minimumMemory)}
}

// HomeGraceBudget is used only after the initializer finishes.
func HomeGraceBudget() map[string]any {
	budget := ContainerMinimum()
	budget["ephemeral-storage"] = mebibytes(graceScratch)
	return budget
}

func davLimit(ready bool) int64 {
	if ready {
		return DAVBurstMilliCPU
	}
	return davCPU
}

// ValidDAVBudget checks the management slot, not the owner's workspace.
// A bootstrap may use only the smaller limit. A ready file service may use
// either approved limit with the same request.
func ValidDAVBudget(r accounting.Requirements, allowBurst bool) bool {
	valid := func(values map[string]string, cpu, memory, scratch int64) bool {
		if len(values) != 3 {
			return false
		}
		m, okMemory := accounting.Bytes(values["memory"])
		s, okScratch := accounting.Bytes(values["ephemeral-storage"])
		return okMemory && okScratch && m == memory && s == scratch && accounting.MatchesMilliCPU(values["cpu"], cpu)
	}
	return valid(r.Requests, minimumCPU, minimumMemory, davScratchRequest) &&
		(valid(r.Limits, davCPU, davMemory, davScratchLimit) ||
			allowBurst && valid(r.Limits, DAVBurstMilliCPU, davMemory, davScratchLimit))
}
