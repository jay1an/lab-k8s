package main

import (
	"math/big"
	"strings"
)

// quantity parses a Kubernetes quantity into milli-units / bytes.
func quantity(value string) (int64, bool) {
	value = strings.TrimSpace(value)
	if value == "" {
		return 0, false
	}
	suffixes := []struct {
		suffix string
		scale  int64
	}{
		{"Ki", 1 << 10}, {"Mi", 1 << 20}, {"Gi", 1 << 30}, {"Ti", 1 << 40}, {"Pi", 1 << 50}, {"Ei", 1 << 60},
		{"k", 1000}, {"M", 1000 * 1000}, {"G", 1000 * 1000 * 1000}, {"T", 1000 * 1000 * 1000 * 1000},
		{"m", -1},
	}
	scale := int64(1)
	for _, item := range suffixes {
		if strings.HasSuffix(value, item.suffix) {
			value = strings.TrimSuffix(value, item.suffix)
			scale = item.scale
			break
		}
	}
	number, ok := new(big.Rat).SetString(value)
	if !ok {
		return 0, false
	}
	if scale == -1 {
		number.Mul(number, big.NewRat(1, 1000))
	} else {
		number.Mul(number, big.NewRat(scale, 1))
	}
	if !number.IsInt() {
		return 0, false
	}
	return number.Num().Int64(), true
}

type container struct {
	Name         string            `json:"name"`
	Resources    resourceClaims    `json:"resources"`
	RestartPolicy string           `json:"restartPolicy,omitempty"`
}

type resourceClaims struct {
	Requests map[string]string `json:"requests"`
	Limits   map[string]string `json:"limits"`
}

type podResource struct {
	CPU    int64
	Memory int64
	GPU    int64
}

func (r podResource) add(other podResource) podResource {
	return podResource{CPU: r.CPU + other.CPU, Memory: r.Memory + other.Memory, GPU: r.GPU + other.GPU}
}

func (r podResource) max(other podResource) podResource {
	return podResource{CPU: maxInt(r.CPU, other.CPU), Memory: maxInt(r.Memory, other.Memory), GPU: maxInt(r.GPU, other.GPU)}
}

func maxInt(a, b int64) int64 {
	if a > b {
		return a
	}
	return b
}

func cpuMillis(value string) (int64, bool) {
	value = strings.TrimSpace(value)
	if strings.HasSuffix(value, "m") {
		number, ok := new(big.Rat).SetString(strings.TrimSuffix(value, "m"))
		if !ok || !number.IsInt() {
			return 0, false
		}
		return number.Num().Int64(), true
	}
	cores, ok := quantity(value)
	if !ok {
		return 0, false
	}
	return cores * 1000, true
}

func containerRequest(c container) podResource {
	var result podResource
	if value, ok := c.Resources.Requests["cpu"]; ok {
		if parsed, ok := cpuMillis(value); ok {
			result.CPU = parsed
		}
	}
	if value, ok := c.Resources.Requests["memory"]; ok {
		if parsed, ok := quantity(value); ok {
			result.Memory = parsed
		}
	}
	if value, ok := c.Resources.Requests["nvidia.com/gpu"]; ok {
		if parsed, ok := quantity(value); ok {
			result.GPU = parsed
		}
	}
	return result
}

// effectiveRequests follows the Kubernetes scheduler: running containers plus
// restartable (sidecar) init containers, the largest regular init container,
// pod overhead and pod-level resources, then an effective resize if present.
func effectiveRequests(item pod) (podResource, bool) {
	pod := item.Spec
	var app, sidecar, initMax podResource
	valid := true
	for _, c := range pod.Containers {
		app = app.add(containerRequest(c))
	}
	for _, c := range pod.InitContainers {
		req := containerRequest(c)
		if c.RestartPolicy == "Always" {
			sidecar = sidecar.add(req)
		} else {
			initMax = initMax.max(req)
		}
	}
	total := app.add(sidecar).max(initMax)
	for key, value := range pod.Overhead {
		switch key {
		case "cpu":
			if parsed, ok := cpuMillis(value); ok {
				total.CPU += parsed
			}
		case "memory":
			if parsed, ok := quantity(value); ok {
				total.Memory += parsed
			}
		}
	}
	if pod.Resources != nil {
		podLevel := podResource{}
		if value, ok := pod.Resources.Requests["cpu"]; ok {
			if parsed, ok := cpuMillis(value); ok {
				podLevel.CPU = parsed
			}
		}
		if value, ok := pod.Resources.Requests["memory"]; ok {
			if parsed, ok := quantity(value); ok {
				podLevel.Memory = parsed
			}
		}
		total = total.max(podLevel)
	}
	for _, status := range item.Status.ContainerStatuses {
		if status.Resources == nil {
			continue
		}
		// An effective in-place resize is reflected in the container status.
		if status.Resources.Requests != nil {
			resized := containerRequest(container{Resources: *status.Resources})
			if resized.CPU > 0 || resized.Memory > 0 {
				total.CPU = maxInt(total.CPU, resized.CPU)
				total.Memory = maxInt(total.Memory, resized.Memory)
			}
		}
	}
	if total.CPU < 0 || total.Memory < 0 || total.GPU < 0 {
		return podResource{}, false
	}
	return total, valid
}
