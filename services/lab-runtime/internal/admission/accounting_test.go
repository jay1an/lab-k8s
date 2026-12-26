package admission

import "testing"

func TestAccountingInitPeaksIncludeEarlierSidecars(t *testing.T) {
	always := "Always"
	container := func(name, cpu, memory string) Container {
		requests := map[string]string{"cpu": cpu, "memory": memory}
		return Container{Name: name, Resources: ResourceRequirements{Requests: requests, Limits: requests}}
	}
	sidecar := container("sidecar", "250m", "64Mi")
	sidecar.RestartPolicy = &always
	init := container("prepare", "2", "256Mi")
	ws := Workload{PodSpec: PodSpec{
		Containers:     []Container{container("app", "500m", "128Mi")},
		InitContainers: []Container{sidecar, init},
	}}
	got, _, err := ws.Totals()
	if err != nil || got.Requests.CPU != 2250 || got.Requests.Memory != 320<<20 || got.Limits.CPU != 2250 || got.Limits.Memory != 320<<20 {
		t.Fatalf("simultaneous prepare and sidecar: %+v %v", got, err)
	}
	ws.PodSpec.InitContainers = []Container{init, sidecar}
	got, _, err = ws.Totals()
	if err != nil || got.Requests.CPU != 2000 || got.Requests.Memory != 256<<20 || got.Limits.CPU != 2000 || got.Limits.Memory != 256<<20 {
		t.Fatalf("sidecar only starts after prepare: %+v %v", got, err)
	}
}

func TestAccountingRejectsInexactOrPartialAmounts(t *testing.T) {
	for _, c := range []ResourceRequirements{
		{Requests: map[string]string{"cpu": "1.0012oops"}},
		{Requests: map[string]string{"memory": "4096.1"}},
		{Limits: map[string]string{"nvidia.com/gpu": "1.0000000000000000000001"}},
		{Requests: map[string]string{"nvidia.com/gpu": "-1"}},
		{Limits: map[string]string{"cpu": "9223372036854776"}},
	} {
		ws := Workload{PodSpec: PodSpec{Containers: []Container{{Name: "app", Resources: c}}}}
		if _, _, err := ws.Totals(); err == nil {
			t.Errorf("accepted %+v", c)
		}
	}
}
