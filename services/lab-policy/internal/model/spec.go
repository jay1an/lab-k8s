package model

import (
	"fmt"
	"math"
	"strconv"
	"strings"
)

const (
	MillicoresPerCPU = int64(1000)
	BytesPerGiB      = int64(1) << 30
	// MaxCPUMillicores is a sanity ceiling (64 vCPU) for a single workspace.
	MaxCPUMillicores = int64(64) * MillicoresPerCPU
	// MaxMemoryBytes is a sanity ceiling (1024 GiB) for a single workspace.
	MaxMemoryBytes = int64(1024) * BytesPerGiB
	MaxGPUCount    = 64
)

// ParseCPUMillicores converts the template's cpu parameter to integer
// millicores. It accepts Kubernetes-style values ("500m", "0.75", "6") and
// rejects anything with more than three decimals, matching the template regex.
func ParseCPUMillicores(raw string) (int64, error) {
	s := strings.TrimSpace(raw)
	if s == "" {
		return 0, fmt.Errorf("cpu is empty")
	}
	if strings.HasSuffix(s, "m") {
		v, err := strconv.ParseInt(strings.TrimSuffix(s, "m"), 10, 64)
		if err != nil || v <= 0 {
			return 0, fmt.Errorf("cpu %q is not a positive millicore value", raw)
		}
		if v > MaxCPUMillicores {
			return 0, fmt.Errorf("cpu %q exceeds %dm", raw, MaxCPUMillicores)
		}
		return v, nil
	}
	whole, frac, hasFrac := strings.Cut(s, ".")
	if strings.HasPrefix(whole, "-") || whole == "" {
		return 0, fmt.Errorf("cpu %q must be positive", raw)
	}
	if hasFrac && len(frac) > 3 {
		return 0, fmt.Errorf("cpu %q has more than three decimals", raw)
	}
	units, err := strconv.ParseInt(whole, 10, 64)
	if err != nil {
		return 0, fmt.Errorf("cpu %q is not a number", raw)
	}
	milli := units * MillicoresPerCPU
	if hasFrac {
		padded := (frac + "000")[:3]
		f, err := strconv.ParseInt(padded, 10, 64)
		if err != nil {
			return 0, fmt.Errorf("cpu %q has an invalid fraction", raw)
		}
		milli += f
	}
	if milli <= 0 {
		return 0, fmt.Errorf("cpu %q must be positive", raw)
	}
	if milli > MaxCPUMillicores {
		return 0, fmt.Errorf("cpu %q exceeds %dm", raw, MaxCPUMillicores)
	}
	return milli, nil
}

// ParseGiBToBytes converts the template's memory or scratch parameter (whole
// or decimal GiB, optional "Gi" suffix) to bytes.
func ParseGiBToBytes(raw string) (int64, error) {
	s := strings.TrimSpace(raw)
	s = strings.TrimSuffix(s, "Gi")
	if s == "" {
		return 0, fmt.Errorf("value is empty")
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || math.IsNaN(f) || math.IsInf(f, 0) {
		return 0, fmt.Errorf("value %q is not a number", raw)
	}
	if f < 0 {
		return 0, fmt.Errorf("value %q must not be negative", raw)
	}
	b := f * float64(BytesPerGiB)
	if b > float64(math.MaxInt64) {
		return 0, fmt.Errorf("value %q is too large", raw)
	}
	return int64(math.Round(b)), nil
}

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
	if s.GPUStandard+s.GPUPremium > MaxGPUCount {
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
