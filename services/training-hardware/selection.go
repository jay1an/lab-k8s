package hardware

import (
	"regexp"
	"strconv"
	"strings"
)

// Request is the complete set of hardware preferences a student may supply.
// There is no host, selector, GPU index or image in this type.
type Request struct {
	NodeCount       int    `json:"node_count,omitempty"`
	GPUCount        *int   `json:"gpu_count,omitempty"`
	GPUTypeID       string `json:"gpu_type_id,omitempty"`
	GPUTier         string `json:"gpu_tier,omitempty"`
	MinGPUMemoryGiB int    `json:"min_gpu_memory_gib,omitempty"`
	Environment     string `json:"environment,omitempty"`
	Launcher        string `json:"launcher,omitempty"`
}

func (r Request) Cards() int {
	if r.GPUCount == nil {
		return 1
	}
	return *r.GPUCount
}

func (r Request) HardwareRequested() bool { return r != (Request{}) }

func (r Request) Candidates() []TrainingProfile { return r.candidates(catalog) }

func (r Request) candidates(profiles []TrainingProfile) []TrainingProfile {
	n := r.Cards()
	if n < 1 || n > MaxCards || (r.Hosts() == 2 && r.Launcher != "torchrun") || r.MinGPUMemoryGiB < 0 || r.MinGPUMemoryGiB > 1024 ||
		(r.Launcher != "" && r.Launcher != "python" && !(r.Launcher == "torchrun" && n > 1)) {
		return nil
	}
	if !r.HardwareRequested() {
		r.GPUTypeID = LegacyType
	}
	if r.GPUTier == "" {
		r.GPUTier = "standard"
	}
	if r.Environment == "" {
		r.Environment = DefaultEnvironment
	}
	var out []TrainingProfile
	for _, p := range profiles {
		if p.GPUTier == r.GPUTier && p.Environment == r.Environment &&
			(r.GPUTypeID == "" || p.GPUTypeID == r.GPUTypeID) &&
			r.MinGPUMemoryGiB*1024 <= p.VisibleMiB && p.Supports(r.Hosts(), n) {
			out = append(out, p)
		}
	}
	return out
}

var (
	hostName      = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)
	driverVersion = regexp.MustCompile(`^[0-9]{1,4}\.[0-9]{1,4}(\.[0-9]{1,4})?$`)
	majorMinor    = regexp.MustCompile(`^[1-9][0-9]?\.(0|[1-9][0-9]?)$`)
)

// ValidNode checks the single DNS label supported by training placements.
func ValidNode(name string) bool { return hostName.MatchString(name) }

func level(value string) int {
	if !majorMinor.MatchString(value) {
		return 0
	}
	major, minor, _ := strings.Cut(value, ".")
	a, _ := strconv.Atoi(major)
	b, _ := strconv.Atoi(minor)
	return a*100 + b
}

// SupportedBy compares CUDA versions numerically, not as floats or text.
func (p TrainingProfile) SupportedBy(driver, driverCUDA string) bool {
	required := level(p.CUDA)
	return required > 0 && driverVersion.MatchString(driver) && level(driverCUDA) >= required
}
