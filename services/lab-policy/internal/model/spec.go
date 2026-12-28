package model

import "fmt"

const (
	MillicoresPerCPU = int64(1000)
	BytesPerGiB      = int64(1) << 30
	// MaxCPUMillicores is a sanity ceiling (64 vCPU) for a single workspace.
	MaxCPUMillicores = int64(64) * MillicoresPerCPU
	// MaxMemoryBytes is a sanity ceiling (1024 GiB) for a single workspace.
	MaxMemoryBytes = int64(1024) * BytesPerGiB
	MaxGPUCount    = 64
)

// Validate checks structural bounds for a spec.
func (s Spec) Validate() error {
	if s.CPUMillicores <= 0 {
		return fmt.Errorf("cpu_millicores must be positive")
	}
	if s.CPUMillicores > MaxCPUMillicores {
		return fmt.Errorf("cpu_millicores exceeds %d", MaxCPUMillicores)
	}
	if s.MemoryBytes <= 0 {
		return fmt.Errorf("memory_bytes must be positive")
	}
	if s.MemoryBytes > MaxMemoryBytes {
		return fmt.Errorf("memory_bytes exceeds %d", MaxMemoryBytes)
	}
	if s.GPUStandard < 0 || s.GPUPremium < 0 {
		return fmt.Errorf("gpu counts must not be negative")
	}
	if s.GPUStandard > MaxGPUCount || s.GPUPremium > MaxGPUCount-s.GPUStandard {
		return fmt.Errorf("gpu count exceeds %d", MaxGPUCount)
	}
	if s.ScratchBytes < 0 {
		return fmt.Errorf("scratch_bytes must not be negative")
	}
	return nil
}

// PoolFor classifies a spec into the pool it occupies. A workspace with any
// premium card is premium; otherwise standard cards mean standard; otherwise
// CPU. Mixed standard/premium requests are rejected by Spec.Validate pools.
func PoolFor(s Spec) (PoolID, error) {
	switch {
	case s.GPUPremium > 0 && s.GPUStandard > 0:
		return "", fmt.Errorf("a workspace cannot mix standard and premium GPUs")
	case s.GPUPremium > 0:
		return PoolGPUPremium, nil
	case s.GPUStandard > 0:
		return PoolGPUStandard, nil
	default:
		return PoolCPU, nil
	}
}
