package model

import "time"

// One entry per tested (whole-card product, image) pair. The runtime has an
// independent allow-list. Do not generate entries from labels or user input.
type TrainingProfile struct {
	GPUTypeID   string `json:"gpu_type_id"`
	GPUTier     string `json:"gpu_tier"`
	Product     string `json:"product"`
	NodeModel   string `json:"node_model"`
	Compute     string `json:"compute_capability"`
	NominalGiB  int    `json:"nominal_memory_gib"`
	VisibleMiB  int    `json:"visible_memory_mib"`
	MaxCards    int    `json:"max_cards"`
	Environment string `json:"environment"`
	ImageDigest string `json:"image_digest"`
	Python      string `json:"python"`
	Torch       string `json:"pytorch"`
	CUDA        string `json:"cuda"`
	CuDNN       string `json:"cudnn"`
}

const DefaultTrainingEnvironment = "pytorch-2.7.1-cu128"

func TrainingProfiles() []TrainingProfile {
	// Prefer the smallest compatible hardware first on automatic requests.
	return []TrainingProfile{{
		GPUTypeID: TrainingGPU, GPUTier: "standard", Product: "Tesla T4", NodeModel: "Tesla-T4",
		Compute: "7.5", NominalGiB: 16, VisibleMiB: 15360, MaxCards: 2,
		Environment: DefaultTrainingEnvironment,
		ImageDigest: "sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed",
		Python:      "3.13.18", Torch: "2.7.1+cu128", CUDA: "12.8", CuDNN: "9.7.1",
	}}
}

// TrainingPlacement is immutable after dispatch, except for the runtime's
// confirmation that the Pod actually landed on the selected node.
type TrainingPlacement struct {
	TrainingProfile
	Node       string    `json:"node"`
	Driver     string    `json:"driver"`
	DriverCUDA string    `json:"driver_cuda"`
	ObservedAt time.Time `json:"observed_at"`
	Confirmed  bool      `json:"confirmed"`
}

func (s TrainingSpec) Cards() int {
	if s.GPUCount == nil {
		return 1
	}
	return *s.GPUCount
}

func (s TrainingSpec) HardwareRequested() bool {
	return s.GPUCount != nil || s.Launcher != "" || s.Environment != "" || s.GPUTier != "" || s.GPUTypeID != "" || s.MinGPUMemoryGiB != 0
}

func (s TrainingSpec) Candidates() []TrainingProfile {
	if s.Cards() < 1 || s.Cards() > 8 || s.MinGPUMemoryGiB < 0 || s.MinGPUMemoryGiB > 1024 ||
		(s.Launcher != "" && s.Launcher != "python" && !(s.Launcher == "torchrun" && s.Cards() > 1)) {
		return nil
	}
	tier, env := s.GPUTier, s.Environment
	if tier == "" {
		tier = "standard"
	}
	if env == "" {
		env = DefaultTrainingEnvironment
	}
	var out []TrainingProfile
	for _, profile := range TrainingProfiles() {
		if profile.GPUTier == tier && profile.Environment == env &&
			(s.GPUTypeID == "" || profile.GPUTypeID == s.GPUTypeID) &&
			s.MinGPUMemoryGiB*1024 <= profile.VisibleMiB && s.Cards() <= profile.MaxCards {
			out = append(out, profile)
		}
	}
	return out
}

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
