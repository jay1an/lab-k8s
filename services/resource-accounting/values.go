package accounting

import (
	"errors"
	"fmt"
)

const GPU = "nvidia.com/gpu"

var (
	ErrCards = errors.New("GPUs are allocated as whole cards only")
	errRange = errors.New("resource total outside exact integer range")
)

// Values contains millicores, bytes and cards respectively.
type Values struct {
	CPU, Memory, GPU int64
}

// Read distinguishes an omitted resource from an unreadable value. Resources
// outside the accounting contract are checked separately by admission.
func Read(values map[string]string) (v Values, err error) {
	var valid bool
	if raw, present := values["cpu"]; present {
		if v.CPU, valid = MilliCPU(raw); !valid {
			return Values{}, fmt.Errorf("invalid cpu quantity %q", raw)
		}
	}
	if raw, present := values["memory"]; present {
		if v.Memory, valid = Bytes(raw); !valid {
			return Values{}, fmt.Errorf("invalid memory quantity %q", raw)
		}
	}
	if raw, present := values[GPU]; present {
		if v.GPU, valid = Cards(raw); !valid {
			return Values{}, ErrCards
		}
	}
	return v, nil
}

func inRange(a, b int64) bool { return a >= 0 && b >= 0 && a <= maxExact-b }

// Add also checks sums across multiple containers and pods.
func (a Values) Add(b Values) (Values, error) {
	if !inRange(a.CPU, b.CPU) || !inRange(a.Memory, b.Memory) || !inRange(a.GPU, b.GPU) {
		return Values{}, errRange
	}
	return Values{CPU: a.CPU + b.CPU, Memory: a.Memory + b.Memory, GPU: a.GPU + b.GPU}, nil
}

func (a Values) peak(b Values) Values {
	return Values{CPU: max(a.CPU, b.CPU), Memory: max(a.Memory, b.Memory), GPU: max(a.GPU, b.GPU)}
}

// Totals keeps the request and limit paths together so both see the same
// container order, init peaks and active sidecars.
type Totals struct {
	Requests, Limits Values
}

func (a Totals) add(b Totals) (Totals, error) {
	r, err := a.Requests.Add(b.Requests)
	if err != nil {
		return Totals{}, err
	}
	l, err := a.Limits.Add(b.Limits)
	if err != nil {
		return Totals{}, err
	}
	return Totals{Requests: r, Limits: l}, nil
}

func (a Totals) peak(b Totals) Totals {
	return Totals{Requests: a.Requests.peak(b.Requests), Limits: a.Limits.peak(b.Limits)}
}

// GPUCount counts whole cards even if only the limit was specified.
func (t Totals) GPUCount() int { return int(max(t.Requests.GPU, t.Limits.GPU)) }
