package main

import (
	"fmt"
	"math/big"
	"strings"
)

const maxSafe = int64(9007199254740991)

var scales = map[string]*big.Rat{
	"n": big.NewRat(1, 1000000000), "u": big.NewRat(1, 1000000), "m": big.NewRat(1, 1000),
	"": big.NewRat(1, 1), "k": big.NewRat(1000, 1), "M": big.NewRat(1000*1000, 1),
	"G": big.NewRat(1000*1000*1000, 1), "T": big.NewRat(1000*1000*1000*1000, 1),
	"P":  big.NewRat(1000*1000*1000*1000*1000, 1),
	"Ki": big.NewRat(1<<10, 1), "Mi": big.NewRat(1<<20, 1), "Gi": big.NewRat(1<<30, 1),
	"Ti": big.NewRat(1<<40, 1), "Pi": big.NewRat(1<<50, 1), "Ei": big.NewRat(1<<60, 1),
}

// quantityBase parses a Kubernetes quantity into base units (cores or bytes).
func quantityBase(value string) (*big.Rat, error) {
	value = strings.TrimSpace(value)
	if value == "" || strings.HasPrefix(value, "-") {
		return nil, fmt.Errorf("empty or negative quantity")
	}
	scale := scales[""]
	for suffix, factor := range scales {
		if suffix != "" && strings.HasSuffix(value, suffix) {
			value = strings.TrimSuffix(value, suffix)
			scale = factor
			break
		}
	}
	number, ok := new(big.Rat).SetString(value)
	if !ok || number.Sign() < 0 {
		return nil, fmt.Errorf("invalid quantity")
	}
	return number.Mul(number, scale), nil
}

func boundedInt(value *big.Rat) (int64, bool) {
	if !value.IsInt() {
		return 0, false
	}
	integer := value.Num()
	if !integer.IsInt64() {
		return 0, false
	}
	number := integer.Int64()
	if number < 0 || number > maxSafe {
		return 0, false
	}
	return number, true
}

// cpuMillis follows Kubernetes Quantity.MilliValue: round up to the next
// whole millicore (123456789n -> 124m).
func cpuMillis(value string) (int64, bool) {
	base, err := quantityBase(value)
	if err != nil {
		return 0, false
	}
	milli := new(big.Rat).Mul(base, big.NewRat(1000, 1))
	if milli.Sign() < 0 {
		return 0, false
	}
	ceil := new(big.Int).Div(
		new(big.Int).Add(milli.Num(), new(big.Int).Sub(milli.Denom(), big.NewInt(1))),
		milli.Denom())
	if !ceil.IsInt64() {
		return 0, false
	}
	result := ceil.Int64()
	if result < 0 || result > maxSafe {
		return 0, false
	}
	return result, true
}

func memoryBytes(value string) (int64, bool) {
	base, err := quantityBase(value)
	if err != nil {
		return 0, false
	}
	return boundedInt(base)
}

type container struct {
	Name          string         `json:"name"`
	Resources     resourceClaims `json:"resources"`
	RestartPolicy string         `json:"restartPolicy,omitempty"`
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

func maxInt(a, b int64) int64 {
	if a > b {
		return a
	}
	return b
}

func maxResource(a, b podResource) podResource {
	return podResource{CPU: maxInt(a.CPU, b.CPU), Memory: maxInt(a.Memory, b.Memory), GPU: maxInt(a.GPU, b.GPU)}
}

func validAdd(a, b int64) (int64, bool) {
	if a < 0 || b < 0 || a > maxSafe-b {
		return 0, false
	}
	return a + b, true
}

// containerRequest rejects invalid values instead of quietly counting zero.
func containerRequest(c container) (podResource, bool) {
	var result podResource
	if value, ok := c.Resources.Requests["cpu"]; ok {
		parsed, valid := cpuMillis(value)
		if !valid {
			return podResource{}, false
		}
		result.CPU = parsed
	}
	if value, ok := c.Resources.Requests["memory"]; ok {
		parsed, valid := memoryBytes(value)
		if !valid {
			return podResource{}, false
		}
		result.Memory = parsed
	}
	if value, ok := c.Resources.Requests["nvidia.com/gpu"]; ok {
		parsed, err := quantityBase(value)
		if err != nil {
			return podResource{}, false
		}
		integer, ok := boundedInt(parsed)
		if !ok {
			return podResource{}, false
		}
		result.GPU = integer
	}
	return result, true
}

func addResources(a, b podResource) (podResource, bool) {
	cpu, okCPU := validAdd(a.CPU, b.CPU)
	memory, okMemory := validAdd(a.Memory, b.Memory)
	gpu, okGPU := validAdd(a.GPU, b.GPU)
	if !okCPU || !okMemory || !okGPU {
		return podResource{}, false
	}
	return podResource{CPU: cpu, Memory: memory, GPU: gpu}, true
}

// effectiveRequests follows kubelet/scheduler semantics:
// restartable sidecars run before and alongside regular init containers, two
// effective container resizes are summed per container, and the final request
// is max(app + sidecars, init + sidecars-at-that-point) plus Pod overhead and
// Pod-level resources.
func effectiveRequests(item pod) (podResource, bool) {
	pod := item.Spec
	appSum := podResource{}
	sidecarSum := podResource{}
	for index, c := range pod.Containers {
		request, ok := containerRequest(c)
		if !ok {
			return podResource{}, false
		}
		if index < len(item.Status.ContainerStatuses) && item.Status.ContainerStatuses[index].Resources != nil {
			resized, valid := containerRequest(container{Resources: *item.Status.ContainerStatuses[index].Resources})
			if valid {
				request = maxResource(request, resized)
			}
		}
		appSum, ok = addResources(appSum, request)
		if !ok {
			return podResource{}, false
		}
	}
	initMax := podResource{}
	for _, c := range pod.InitContainers {
		request, ok := containerRequest(c)
		if !ok {
			return podResource{}, false
		}
		if c.RestartPolicy == "Always" {
			sidecarSum, ok = addResources(sidecarSum, request)
			if !ok {
				return podResource{}, false
			}
			continue
		}
		withSidecars, ok := addResources(request, sidecarSum)
		if !ok {
			return podResource{}, false
		}
		if withSidecars.CPU > initMax.CPU {
			initMax.CPU = withSidecars.CPU
		}
		if withSidecars.Memory > initMax.Memory {
			initMax.Memory = withSidecars.Memory
		}
		if withSidecars.GPU > initMax.GPU {
			initMax.GPU = withSidecars.GPU
		}
	}
	total, ok := addResources(appSum, sidecarSum)
	if !ok {
		return podResource{}, false
	}
	total = maxResource(total, initMax)
	for key, value := range pod.Overhead {
		switch key {
		case "cpu":
			parsed, valid := cpuMillis(value)
			if !valid {
				return podResource{}, false
			}
			sum, valid := validAdd(total.CPU, parsed)
			if !valid {
				return podResource{}, false
			}
			total.CPU = sum
		case "memory":
			parsed, valid := memoryBytes(value)
			if !valid {
				return podResource{}, false
			}
			sum, valid := validAdd(total.Memory, parsed)
			if !valid {
				return podResource{}, false
			}
			total.Memory = sum
		}
	}
	if pod.Resources != nil {
		podLevel := podResource{}
		if value, present := pod.Resources.Requests["cpu"]; present {
			parsed, valid := cpuMillis(value)
			if !valid {
				return podResource{}, false
			}
			podLevel.CPU = parsed
		}
		if value, present := pod.Resources.Requests["memory"]; present {
			parsed, valid := memoryBytes(value)
			if !valid {
				return podResource{}, false
			}
			podLevel.Memory = parsed
		}
		total = maxResource(total, podLevel)
	}
	return total, true
}
