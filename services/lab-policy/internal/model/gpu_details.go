package model

import "regexp"

// GPUDetails is the optional read extension negotiated with Resources. The
// driver's advertised CUDA version is independent of PyTorch's build.
type GPUDetails struct {
	Driver      string   `json:"driver,omitempty"`
	CUDA        string   `json:"driver_cuda,omitempty"`
	Compute     string   `json:"compute_capability,omitempty"`
	Temperature *float64 `json:"temperature_c,omitempty"`
	Power       *float64 `json:"power_w,omitempty"`
	PowerLimit  *float64 `json:"power_limit_w,omitempty"`
}

var driverNumber = regexp.MustCompile(`^[0-9]{1,4}\.[0-9]{1,4}(\.[0-9]{1,4})?$`)
var cudaNumber = regexp.MustCompile(`^[0-9]{1,2}\.[0-9]{1,2}$`)

func (d *GPUDetails) Valid() bool {
	return d != nil && (d.Driver == "" || driverNumber.MatchString(d.Driver)) &&
		(d.CUDA == "" || d.Driver != "" && cudaNumber.MatchString(d.CUDA)) &&
		(d.Compute == "" || cudaNumber.MatchString(d.Compute)) &&
		(d.Temperature == nil || *d.Temperature >= 0 && *d.Temperature <= 150) &&
		(d.Power == nil || *d.Power >= 0 && *d.Power <= 5000) &&
		(d.PowerLimit == nil || *d.PowerLimit > 0 && *d.PowerLimit <= 5000)
}
