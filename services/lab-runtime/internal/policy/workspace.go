package policy

import "encoding/json"

// UnmarshalJSON accepts the frozen v1.1 flat resource counters and Policy's
// nested WorkspaceView.spec. Only resource counts may come from spec. Explicit
// top-level counters, including zero, take precedence during a rolling upgrade.
func (w *WorkspaceProjection) UnmarshalJSON(raw []byte) error {
	type projection WorkspaceProjection
	var wire struct {
		projection
		Spec *struct {
			CPUMillicores int64 `json:"cpu_millicores"`
			MemoryBytes   int64 `json:"memory_bytes"`
			GPUStandard   int   `json:"gpu_standard"`
			GPUPremium    int   `json:"gpu_premium"`
		} `json:"spec"`
		CPUMillicores *int64 `json:"cpu_millicores"`
		MemoryBytes   *int64 `json:"memory_bytes"`
		GPUStandard   *int   `json:"gpu_standard"`
		GPUPremium    *int   `json:"gpu_premium"`
	}
	if err := json.Unmarshal(raw, &wire); err != nil {
		return err
	}
	*w = WorkspaceProjection(wire.projection)
	if defaults := wire.Spec; defaults != nil {
		w.CPUMillicores, w.MemoryBytes = defaults.CPUMillicores, defaults.MemoryBytes
		w.GPUStandard, w.GPUPremium = defaults.GPUStandard, defaults.GPUPremium
	}
	if wire.CPUMillicores != nil {
		w.CPUMillicores = *wire.CPUMillicores
	}
	if wire.MemoryBytes != nil {
		w.MemoryBytes = *wire.MemoryBytes
	}
	if wire.GPUStandard != nil {
		w.GPUStandard = *wire.GPUStandard
	}
	if wire.GPUPremium != nil {
		w.GPUPremium = *wire.GPUPremium
	}
	return nil
}
