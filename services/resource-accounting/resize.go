package accounting

import "fmt"

// ResizeStatus is optional. During a resize, Kubernetes reports actuated resources
// and, independently, the resources already allocated by the node.
type ResizeStatus struct {
	ContainerStatuses     []ContainerStatus `json:"containerStatuses,omitempty"`
	InitContainerStatuses []ContainerStatus `json:"initContainerStatuses,omitempty"`
	Conditions            []Condition       `json:"conditions,omitempty"`
	Resources             *Requirements     `json:"resources,omitempty"`
	AllocatedResources    map[string]string `json:"allocatedResources,omitempty"`
}

type Condition struct {
	Type   string `json:"type"`
	Reason string `json:"reason"`
}

type ContainerStatus struct {
	Name               string            `json:"name"`
	Resources          *Requirements     `json:"resources,omitempty"`
	AllocatedResources map[string]string `json:"allocatedResources,omitempty"`
}

type resize struct {
	byName     map[string]ContainerStatus
	infeasible bool
}

func (s ResizeStatus) index() (resize, error) {
	r := resize{}
	for _, condition := range s.Conditions {
		if condition.Type == "PodResizePending" && condition.Reason == "Infeasible" {
			r.infeasible = true
		}
	}
	for _, rows := range [][]ContainerStatus{s.ContainerStatuses, s.InitContainerStatuses} {
		for _, row := range rows {
			if row.Resources == nil {
				continue
			}
			if r.byName == nil {
				r.byName = make(map[string]ContainerStatus)
			}
			if _, exists := r.byName[row.Name]; exists || row.Name == "" {
				return resize{}, fmt.Errorf("ambiguous resize status for %q", row.Name)
			}
			r.byName[row.Name] = row
		}
	}
	return r, nil
}

func (r resize) adjust(name string, desired Totals) (Totals, error) {
	row := r.byName[name]
	return r.apply(desired, row.Resources, row.AllocatedResources)
}

func (r resize) apply(desired Totals, current *Requirements, allocated map[string]string) (Totals, error) {
	if current == nil {
		return desired, nil
	}
	active, err := current.amounts()
	if err != nil {
		return Totals{}, err
	}
	assigned, err := Read(allocated)
	if err != nil {
		return Totals{}, err
	}
	active.Requests = active.Requests.peak(assigned)
	if r.infeasible {
		return active, nil
	}
	return desired.peak(active), nil
}
