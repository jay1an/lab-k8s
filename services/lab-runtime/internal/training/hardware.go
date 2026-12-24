package training

import (
	"regexp"
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/policy"
)

// Runtime approves what it can independently construct from a pinned image.
// Neither a profile from Policy nor a user request can supply an image URL.
var certified = []policy.TrainingProfile{{
	GPUTypeID: "tesla-t4-16gb", GPUTier: "standard", Product: "Tesla T4", NodeModel: "Tesla-T4",
	Compute: "7.5", NominalGiB: 16, VisibleMiB: 15360, MaxCards: 2,
	Environment: "pytorch-2.7.1-cu128", ImageDigest: strings.TrimPrefix(Image, "lab.local/gpu-dev@"),
	Python: "3.13.18", Torch: "2.7.1+cu128", CUDA: "12.8", CuDNN: "9.7.1",
}}

var nodeName = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)
var driver = regexp.MustCompile(`^[0-9]{1,4}\.[0-9]{1,4}(\.[0-9]{1,4})?$`)
var cuda = regexp.MustCompile(`^[0-9]{1,2}\.[0-9]{1,2}$`)

func cudaLevel(version string) int {
	if !cuda.MatchString(version) {
		return 0
	}
	major, minor, _ := strings.Cut(version, ".")
	a, _ := strconv.Atoi(major)
	b, _ := strconv.Atoi(minor)
	return a*100 + b
}

func validHardware(p Plan) bool {
	s, chosen := p.Spec, p.Placement
	if s.GPUCount == nil {
		// Original single-card contract during a rolling upgrade.
		return chosen == nil && s.GPUTier == "" && s.GPUTypeID == "" && s.Launcher == "" && s.MinGPUMemoryGiB == 0 && s.Environment == ""
	}
	count := s.Cards()
	if count < 1 || count > 8 || s.MinGPUMemoryGiB < 0 || s.MinGPUMemoryGiB > 1024 ||
		(s.Launcher != "" && s.Launcher != "python" && !(s.Launcher == "torchrun" && count > 1)) {
		return false
	}
	tier, env := s.GPUTier, s.Environment
	if tier == "" {
		tier = "standard"
	}
	if env == "" {
		env = "pytorch-2.7.1-cu128"
	}
	for _, profile := range certified {
		if env != profile.Environment || tier != profile.GPUTier || count > profile.MaxCards ||
			s.MinGPUMemoryGiB*1024 > profile.VisibleMiB || (s.GPUTypeID != "" && s.GPUTypeID != profile.GPUTypeID) {
			continue
		}
		if p.Phase == "prepare" {
			return chosen == nil
		}
		if chosen != nil && chosen.TrainingProfile == profile && nodeName.MatchString(chosen.Node) &&
			!chosen.ObservedAt.IsZero() && driver.MatchString(chosen.Driver) &&
			cudaLevel(chosen.DriverCUDA) >= cudaLevel(profile.CUDA) {
			return true
		}
	}
	return false
}

func selectors(p Plan) obj {
	// The preparation job still runs without a GPU or a placement.
	profile := certified[0]
	sel := obj{"lab.example/role": "compute"}
	if p.Placement != nil {
		profile = p.Placement.TrainingProfile
		sel["kubernetes.io/hostname"] = p.Placement.Node
	}
	sel["lab.example/pool"] = "gpu-" + profile.GPUTier
	sel["lab.example/gpu-model"] = profile.NodeModel
	return sel
}
