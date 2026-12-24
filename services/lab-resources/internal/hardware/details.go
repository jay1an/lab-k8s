// Package hardware carries optional, numeric NVIDIA telemetry. Missing
// sensors never invalidate a card's inventory or allocation.
package hardware

import (
	"math"
	"regexp"
	"strconv"
	"strings"
)

type Details struct {
	Driver      string   `json:"driver,omitempty"`
	CUDA        string   `json:"driver_cuda,omitempty"`
	Compute     string   `json:"compute_capability,omitempty"`
	Temperature *float64 `json:"temperature_c,omitempty"`
	Power       *float64 `json:"power_w,omitempty"`
	PowerLimit  *float64 `json:"power_limit_w,omitempty"`
}

var driver = regexp.MustCompile(`^[0-9]{1,4}\.[0-9]{1,4}(\.[0-9]{1,4})?$`)
var version = regexp.MustCompile(`^[0-9]{1,2}\.[0-9]{1,2}$`)

func Reading(raw string, upper float64) *float64 {
	x, err := strconv.ParseFloat(strings.TrimSpace(raw), 64)
	if err != nil || math.IsNaN(x) || x < 0 || x > upper {
		return nil
	}
	return &x
}

func (d *Details) Clean() *Details {
	if d == nil {
		return nil
	}
	v := *d
	if !driver.MatchString(v.Driver) {
		v.Driver = ""
	}
	if v.Driver == "" || !version.MatchString(v.CUDA) {
		v.CUDA = ""
	}
	if !version.MatchString(v.Compute) {
		v.Compute = ""
	}
	if v.Temperature != nil && (*v.Temperature < 0 || *v.Temperature > 150) {
		v.Temperature = nil
	}
	if v.Power != nil && (*v.Power < 0 || *v.Power > 5000) {
		v.Power = nil
	}
	if v.PowerLimit != nil && (*v.PowerLimit <= 0 || *v.PowerLimit > 5000) {
		v.PowerLimit = nil
	}
	if v == (Details{}) {
		return nil
	}
	return &v
}
