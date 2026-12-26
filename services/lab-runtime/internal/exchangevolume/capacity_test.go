package exchangevolume

import "testing"

func TestClaimAndVolumeCapacityUseDistinctFields(t *testing.T) {
	for _, tc := range []struct {
		want, capacity          string
		validClaim, validVolume bool
	}{
		{"10Gi", "1Gi", true, false},
		{"1Gi", "10Gi", false, true},
		{"10737418240", "10240Mi", true, true},
		{"", "", false, false},
		{"huge", "0", false, false},
	} {
		spec := map[string]any{
			"resources": map[string]any{"requests": map[string]any{"storage": tc.want}},
			"capacity":  map[string]any{"storage": tc.capacity},
		}
		if ValidClaimCapacity(spec) != tc.validClaim || ValidVolumeCapacity(spec) != tc.validVolume {
			t.Fatalf("confused PVC request and PV capacity: %+v", tc)
		}
	}
}
