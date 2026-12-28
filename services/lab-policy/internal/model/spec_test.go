package model

import (
	"math"
	"testing"
)

func TestSpecTotalGPUCount(t *testing.T) {
	for _, tc := range []struct {
		standard, premium int
		valid             bool
	}{
		{0, MaxGPUCount, true},
		{MaxGPUCount, 0, true},
		{MaxGPUCount, 1, false},
		{1, MaxGPUCount, false},
		{math.MaxInt, 1, false},
		{0, -1, false},
	} {
		spec := Spec{CPUMillicores: MillicoresPerCPU, MemoryBytes: BytesPerGiB, GPUStandard: tc.standard, GPUPremium: tc.premium}
		if err := spec.Validate(); (err == nil) != tc.valid {
			t.Errorf("standard=%d premium=%d: err=%v, want valid=%t", tc.standard, tc.premium, err, tc.valid)
		}
	}
}
