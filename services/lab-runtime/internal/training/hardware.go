package training

import (
	"lab.example.org/lab-runtime/internal/policy"
	"lab.internal/training-hardware"
)

// Resolve only against the catalogue embedded in this Runtime. The image,
// tier and model supplied by Policy are assertions, never configuration.
func certifiedProfile(p Plan) (policy.TrainingProfile, bool) {
	s, chosen := p.Spec, p.Placement
	if s.GPUCount == nil && s.HardwareRequested() {
		// Policy normalizes explicit preferences to a concrete count before
		// issuing a plan. Only old single-card plans may omit the count.
		return policy.TrainingProfile{}, false
	}
	for _, profile := range s.Candidates() {
		if p.Phase == "prepare" || !s.HardwareRequested() {
			// All candidates share one environment and one image. CPU-only
			// preparation does not reserve GPUs or pin a host.
			return profile, chosen == nil
		}
		if chosen != nil && chosen.TrainingProfile == profile && hardware.ValidNode(chosen.Node) &&
			!chosen.ObservedAt.IsZero() && profile.SupportedBy(chosen.Driver, chosen.DriverCUDA) {
			return profile, true
		}
	}
	return policy.TrainingProfile{}, false
}

func selectors(profile policy.TrainingProfile, chosen *policy.TrainingPlacement) obj {
	sel := obj{
		"lab.example/role":      "compute",
		"lab.example/pool":      "gpu-" + profile.GPUTier,
		"lab.example/gpu-model": profile.NodeModel,
	}
	if chosen != nil {
		sel["kubernetes.io/hostname"] = chosen.Node
	}
	return sel
}
