// Package params turns resolved Coder build parameters into canonical units.
package params

import (
	"fmt"
	"strconv"
	"strings"

	"lab.internal/lab-policy/internal/model"
)

const (
	BytesPerGiB = int64(1) << 30
	NameCPU     = "cpu"
	NameMemory  = "memory"
	NameGPU     = "gpu_count"
	NameScratch = "scratch_gib"
)

// Spec derives the resource request from the build parameters Coder will apply.
// Unknown or malformed values fail closed.
func Spec(pairs []struct{ Name, Value string }) (model.Spec, error) {
	values := map[string]string{}
	for _, p := range pairs {
		values[p.Name] = p.Value
	}
	cpu, ok := values[NameCPU]
	if !ok {
		return model.Spec{}, fmt.Errorf("template parameter %q is missing", NameCPU)
	}
	mem, ok := values[NameMemory]
	if !ok {
		return model.Spec{}, fmt.Errorf("template parameter %q is missing", NameMemory)
	}
	s := model.Spec{}
	var err error
	if s.CPUMillicores, err = ParseCPU(cpu); err != nil {
		return model.Spec{}, err
	}
	if s.MemoryBytes, err = ParseGiB(mem); err != nil {
		return model.Spec{}, err
	}
	if v, ok := values[NameGPU]; ok && v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 || n > 64 {
			return model.Spec{}, fmt.Errorf("gpu_count %q is invalid", v)
		}
		s.GPUStandard = n
	}
	if v, ok := values[NameScratch]; ok && v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 {
			return model.Spec{}, fmt.Errorf("scratch_gib %q is invalid", v)
		}
		s.ScratchBytes = int64(n) * BytesPerGiB
	}
	return s, nil
}

// ParseCPU accepts "500m", "0.75" or "6".
func ParseCPU(raw string) (int64, error) {
	s := strings.TrimSpace(raw)
	if strings.HasSuffix(s, "m") {
		n, err := strconv.ParseInt(strings.TrimSuffix(s, "m"), 10, 64)
		if err != nil || n <= 0 {
			return 0, fmt.Errorf("cpu %q is not a positive millicore value", raw)
		}
		return n, nil
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || f <= 0 {
		return 0, fmt.Errorf("cpu %q is not a positive number", raw)
	}
	return int64(f*1000 + 0.5), nil
}

// ParseGiB accepts "1", "2.5" or "4Gi".
func ParseGiB(raw string) (int64, error) {
	s := strings.TrimSuffix(strings.TrimSpace(raw), "Gi")
	f, err := strconv.ParseFloat(s, 64)
	if err != nil || f <= 0 {
		return 0, fmt.Errorf("memory %q is not a positive GiB value", raw)
	}
	return int64(f*float64(BytesPerGiB) + 0.5), nil
}
