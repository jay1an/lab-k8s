package model

import "lab.internal/training-hardware"

type TrainingProfile = hardware.TrainingProfile
type TrainingPlacement = hardware.TrainingPlacement

const TrainingGPU = hardware.LegacyType
const DefaultTrainingEnvironment = hardware.DefaultEnvironment

func TrainingProfiles() []TrainingProfile { return hardware.Profiles() }

func (s TrainingSpec) Charge(profile TrainingProfile) Spec {
	spec := Spec{CPUMillicores: int64(s.CPU) * 1000, MemoryBytes: int64(s.MemoryGiB) << 30, GPUTypeID: profile.GPUTypeID}
	if profile.GPUTier == "premium" {
		spec.GPUPremium = s.Cards()
	} else {
		spec.GPUStandard = s.Cards()
	}
	return spec
}

// Charges must remain recoverable after a catalogue or environment upgrade.
func (p TrainingPlan) Charge() Spec {
	if p.Phase == "prepare" {
		return p.Spec.Resources("prepare")
	}
	if p.Placement != nil {
		return p.Spec.Charge(p.Placement.TrainingProfile)
	}
	return p.Spec.Charge(TrainingProfile{GPUTypeID: TrainingGPU, GPUTier: "standard"})
}
