package accounting

import "fmt"

// These projections intentionally exclude image names, command lines, mounts
// and environment variables. They can be decoded directly from Kubernetes JSON.
type Requirements struct {
	Requests map[string]string `json:"requests,omitempty"`
	Limits   map[string]string `json:"limits,omitempty"`
}

type Container struct {
	Name          string       `json:"name"`
	RestartPolicy string       `json:"restartPolicy,omitempty"`
	Resources     Requirements `json:"resources"`
}

type Spec struct {
	InitContainers []Container       `json:"initContainers,omitempty"`
	Containers     []Container       `json:"containers"`
	Resources      *Requirements     `json:"resources,omitempty"`
	Overhead       map[string]string `json:"overhead,omitempty"`
}

func (r Requirements) amounts() (Totals, error) {
	requests, err := Read(r.Requests)
	if err != nil {
		return Totals{}, err
	}
	limits, err := Read(r.Limits)
	if err != nil {
		return Totals{}, err
	}
	// An exclusive device specified only as a limit also reserves that device.
	if _, specified := r.Requests[GPU]; !specified {
		requests.GPU = limits.GPU
	}
	return Totals{Requests: requests, Limits: limits}, nil
}

// Effective follows the container ordering in Kubernetes PodRequests. Init
// containers run in sequence. Each restartable init stays resident for all
// subsequent steps and for the application. Take a peak per resource, then
// apply any explicit pod-level CPU/memory budget, then add overhead once.
// Pass an empty ResizeStatus when admitting a new object.
func (s Spec) Effective(status ResizeStatus) (Totals, error) {
	resized, err := status.index()
	if err != nil {
		return Totals{}, err
	}
	var running, peak Totals
	for _, c := range s.InitContainers {
		restartable := c.RestartPolicy == "Always"
		step, err := c.Resources.amounts()
		if err == nil && restartable {
			step, err = resized.adjust(c.Name, step)
		}
		if err != nil {
			return Totals{}, fmt.Errorf("init container %q: %w", c.Name, err)
		}
		active, err := running.add(step)
		if err != nil {
			return Totals{}, err
		}
		peak = peak.peak(active)
		if restartable {
			running = active
		}
	}
	for _, c := range s.Containers {
		app, err := c.Resources.amounts()
		if err == nil {
			app, err = resized.adjust(c.Name, app)
		}
		if err != nil {
			return Totals{}, fmt.Errorf("container %q: %w", c.Name, err)
		}
		running, err = running.add(app)
		if err != nil {
			return Totals{}, err
		}
	}
	total := running.peak(peak)
	if s.Resources != nil {
		pod, err := s.Resources.amounts()
		if err != nil {
			return Totals{}, fmt.Errorf("pod: %w", err)
		}
		pod, err = resized.apply(pod, status.Resources, status.AllocatedResources)
		if err != nil {
			return Totals{}, err
		}
		total.Requests.override(s.Resources.Requests, pod.Requests)
		total.Limits.override(s.Resources.Limits, pod.Limits)
	}
	if len(s.Overhead) > 0 {
		overhead, err := Read(s.Overhead)
		if err != nil {
			return Totals{}, fmt.Errorf("overhead: %w", err)
		}
		total.Requests, err = total.Requests.Add(overhead)
		if err != nil {
			return Totals{}, err
		}
		// An unset limit stays unset even if the runtime incurs overhead.
		if total.Limits.CPU == 0 {
			overhead.CPU = 0
		}
		if total.Limits.Memory == 0 {
			overhead.Memory = 0
		}
		if total.Limits.GPU == 0 {
			overhead.GPU = 0
		}
		total.Limits, err = total.Limits.Add(overhead)
		if err != nil {
			return Totals{}, err
		}
	}
	return total, nil
}

func (v *Values) override(declared map[string]string, pod Values) {
	if _, ok := declared["cpu"]; ok {
		v.CPU = pod.CPU
	}
	if _, ok := declared["memory"]; ok {
		v.Memory = pod.Memory
	}
}
