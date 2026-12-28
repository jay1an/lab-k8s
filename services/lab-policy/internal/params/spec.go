// Package params turns resolved Coder build parameters into canonical units.
package params

import (
	"fmt"
	"regexp"
	"strconv"
	"strings"

	"lab.internal/lab-policy/internal/model"
)

const (
	NameCPU     = "cpu"
	NameMemory  = "memory"
	NameGPU     = "gpu_count"
	NameGPUType = "gpu_type_id"
	NameScratch = "scratch_gib"
)

var (
	gpuTypeID = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,63}$`)
	decimal   = regexp.MustCompile(`^(0|[1-9][0-9]*)(?:[.]([0-9]{1,3}))?$`)
	milliCPU  = regexp.MustCompile(`^[1-9][0-9]*m$`)
)

// Spec derives the resource request from the build parameters Coder will apply.
// Unknown or malformed values fail closed.
func Spec(pairs []struct{ Name, Value string }) (model.Spec, error) {
	values := map[string]string{}
	for _, p := range pairs {
		if _, found := values[p.Name]; found {
			return model.Spec{}, fmt.Errorf("duplicate template parameter %q", p.Name)
		}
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
		if err != nil || n < 0 || n > model.MaxGPUCount {
			return model.Spec{}, fmt.Errorf("gpu_count %q is invalid", v)
		}
		if n > 0 {
			typeID := strings.TrimSpace(values[NameGPUType])
			if !gpuTypeID.MatchString(typeID) {
				return model.Spec{}, fmt.Errorf("gpu_type_id is required for a GPU request")
			}
			s.GPUTypeID = typeID
		}
		s.GPUStandard = n
	}
	if v, ok := values[NameScratch]; ok && v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n != 0 {
			return model.Spec{}, fmt.Errorf("scratch is disabled for this round (scratch_gib=%q)", v)
		}
		s.ScratchBytes = 0
	}
	return s, nil
}

// The Coder template accepts at most three decimal places. Parse the
// thousandths directly so no float rounding can change an admission.
func thousandths(text string) (int64, error) {
	parts := decimal.FindStringSubmatch(text)
	if parts == nil {
		return 0, fmt.Errorf("expected a positive decimal with at most three fractional digits")
	}
	return strconv.ParseInt(parts[1]+(parts[2] + "000")[:3], 10, 64)
}

func ParseCPU(raw string) (int64, error) {
	text := strings.TrimSpace(raw)
	var n int64
	var err error
	if milliCPU.MatchString(text) {
		n, err = strconv.ParseInt(strings.TrimSuffix(text, "m"), 10, 64)
	} else {
		n, err = thousandths(text)
	}
	if err != nil || n <= 0 || n > model.MaxCPUMillicores {
		return 0, fmt.Errorf("cpu %q must be between 1m and %dm", raw, model.MaxCPUMillicores)
	}
	return n, nil
}

func ParseGiB(raw string) (int64, error) {
	n, err := thousandths(strings.TrimSuffix(strings.TrimSpace(raw), "Gi"))
	if err != nil || n <= 0 || n > model.MaxMemoryBytes*1000/model.BytesPerGiB {
		return 0, fmt.Errorf("memory %q must be positive and at most %d GiB", raw, model.MaxMemoryBytes/model.BytesPerGiB)
	}
	// Match the scheduler's Quantity.Value(), which rounds a partial byte up.
	return (n*model.BytesPerGiB + 999) / 1000, nil
}
