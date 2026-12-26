package accounting

import (
	"errors"
	"testing"
)

func budget(cpu, memory string) Requirements {
	return Requirements{
		Requests: map[string]string{"cpu": cpu, "memory": memory},
		Limits:   map[string]string{"cpu": cpu, "memory": memory},
	}
}

func TestPhasePeaksAreIndependent(t *testing.T) {
	spec := Spec{
		InitContainers: []Container{
			{Name: "prepare", Resources: budget("2", "10Mi")},
			{Name: "cache", Resources: budget("250m", "64Mi"), RestartPolicy: "Always"},
			{Name: "load", Resources: budget("1", "500Mi")},
			{Name: "logger", Resources: budget("500m", "64Mi"), RestartPolicy: "Always"},
		},
		Containers: []Container{
			{Name: "main", Resources: budget("500m", "64Mi")},
			{Name: "worker", Resources: budget("300m", "32Mi")},
		},
		Overhead: map[string]string{"cpu": "25m", "memory": "16Mi"},
	}
	got, err := spec.Effective(ResizeStatus{})
	if err != nil {
		t.Fatal(err)
	}
	// CPU peaks during prepare. Memory peaks during load with cache but not logger.
	want := Values{CPU: 2025, Memory: 580 << 20}
	if got.Requests != want || got.Limits != want {
		t.Fatalf("peak = %+v, want %+v", got, want)
	}
}

func TestResizeTracksActualAndAllocatedByName(t *testing.T) {
	spec := Spec{Containers: []Container{{Name: "dev", Resources: budget("4", "1Gi")}, {Name: "tool", Resources: budget("500m", "64Mi")}}}
	dev, tool := budget("2", "3Gi"), budget("100m", "32Mi")
	status := ResizeStatus{ContainerStatuses: []ContainerStatus{
		{Name: "tool", Resources: &tool},
		{Name: "dev", Resources: &dev, AllocatedResources: map[string]string{"cpu": "3"}},
	}}
	got, err := spec.Effective(status)
	if err != nil || got.Requests.CPU != 4500 || got.Requests.Memory != 3136<<20 {
		t.Fatalf("in progress = %+v, %v", got, err)
	}
	status.Conditions = []Condition{{Type: "PodResizePending", Reason: "Infeasible"}}
	got, err = spec.Effective(status)
	if err != nil || got.Requests.CPU != 3100 || got.Limits.CPU != 2100 || got.Requests.Memory != 3104<<20 {
		t.Fatalf("rejected resize = %+v, %v", got, err)
	}
}

func TestPodOverridesOnlyDeclaredFieldsBeforeOverhead(t *testing.T) {
	cpu := Requirements{Requests: map[string]string{"cpu": "2"}}
	spec := Spec{
		Containers: []Container{
			{Name: "dev", Resources: Requirements{Requests: map[string]string{"cpu": "1", "memory": "256Mi"}, Limits: map[string]string{GPU: "2"}}},
		},
		Resources: &cpu, Overhead: map[string]string{"cpu": "250m", "memory": "32Mi"},
	}
	got, err := spec.Effective(ResizeStatus{})
	if err != nil || got.Requests != (Values{CPU: 2250, Memory: 288 << 20, GPU: 2}) || got.Limits != (Values{GPU: 2}) {
		t.Fatalf("overrides = %+v, %v", got, err)
	}
	active := budget("3", "768Mi")
	got, err = spec.Effective(ResizeStatus{Resources: &active, AllocatedResources: map[string]string{"cpu": "4"}})
	if err != nil || got.Requests != (Values{CPU: 4250, Memory: 288 << 20, GPU: 2}) || got.Limits != (Values{GPU: 2}) {
		t.Fatalf("pod resize = %+v, %v", got, err)
	}
}

func TestMalformedInputsDoNotProducePartialValues(t *testing.T) {
	normal := budget("1", "1Gi")
	invalid := budget("2.1x", "1Gi")
	spec := Spec{Containers: []Container{{Name: "dev", Resources: normal}}}
	for _, bad := range []ResizeStatus{
		{ContainerStatuses: []ContainerStatus{{Name: "dev", Resources: &invalid}}},
		{ContainerStatuses: []ContainerStatus{{Resources: &normal}}},
		{ContainerStatuses: []ContainerStatus{{Name: "dev", Resources: &normal}, {Name: "dev", Resources: &normal}}},
		{ContainerStatuses: []ContainerStatus{{Name: "dev", Resources: &normal, AllocatedResources: map[string]string{"cpu": "?"}}}},
	} {
		if got, err := spec.Effective(bad); err == nil || got != (Totals{}) {
			t.Errorf("used malformed resize: %+v %v", got, err)
		}
	}
	spec.Containers = append(spec.Containers, Container{Name: "bad", Resources: Requirements{Requests: map[string]string{GPU: "0.5"}}})
	if got, err := spec.Effective(ResizeStatus{}); !errors.Is(err, ErrCards) || got != (Totals{}) {
		t.Fatalf("GPU error: %+v %v", got, err)
	}
	for _, v := range []Values{{CPU: maxExact}, {Memory: maxExact}, {GPU: maxExact}, {CPU: -1}} {
		if got, err := v.Add(Values{CPU: 1, Memory: 1, GPU: 1}); err == nil || got != (Values{}) {
			t.Fatalf("unsafe add: %+v %v", got, err)
		}
	}
}
