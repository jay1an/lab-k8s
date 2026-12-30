package controller

import (
	"strconv"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.internal/resource-accounting"
)

// Choose by device allocation and name, not container order. An unexpected
// split between application containers has no unambiguous single lifetime.
func workspaceGPUInterval(pod map[string]any, cards int) *policy.GPUInterval {
	if cards < 1 {
		return nil
	}
	name := ""
	for _, item := range asSlice(nestedMap(pod, "spec")["containers"]) {
		c, _ := item.(map[string]any)
		resources := nestedMap(c, "resources")
		raw := stringOf(nestedMap(resources, "limits")[accounting.GPU])
		if raw == "" {
			raw = stringOf(nestedMap(resources, "requests")[accounting.GPU])
		}
		if raw == "" || raw == "0" {
			continue
		}
		if raw != strconv.Itoa(cards) || name != "" {
			return nil
		}
		name = stringOf(c["name"])
		if name == "" {
			return nil
		}
	}
	if name == "" {
		return nil
	}
	var found map[string]any
	for _, item := range asSlice(nestedMap(pod, "status")["containerStatuses"]) {
		c, _ := item.(map[string]any)
		if stringOf(c["name"]) != name {
			continue
		}
		if found != nil {
			return nil
		}
		found = c
	}
	return policy.ContainerInterval(nestedMap(found, "state"))
}
