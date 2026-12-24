package main

import (
	"context"
	"encoding/xml"
	"os/exec"
	"time"
)

// nvidia-smi's driver CUDA value is not the training container's CUDA
// runtime. The XML query is needed only after a driver change or restart.
type driverInfo struct {
	Version string `xml:"driver_version"`
	CUDA    string `xml:"cuda_version"`
}

func (d *driverInfo) attach(ctx context.Context, path string, doc *sample) {
	if len(doc.GPUs) == 0 || doc.GPUs[0].Details == nil {
		return
	}
	version := doc.GPUs[0].Details.Driver
	if version == "" {
		return
	}
	if d.Version != version || d.CUDA == "" {
		child, cancel := context.WithTimeout(ctx, 3*time.Second)
		defer cancel()
		raw, err := exec.CommandContext(child, path, "-q", "-x").Output()
		var next driverInfo
		if err != nil || xml.Unmarshal(raw, &next) != nil || next.Version != version {
			return
		}
		*d = next
	}
	for i := range doc.GPUs {
		if details := doc.GPUs[i].Details; details != nil && details.Driver == d.Version {
			details.CUDA = d.CUDA
			doc.GPUs[i].Details = details.Clean()
		}
	}
}
