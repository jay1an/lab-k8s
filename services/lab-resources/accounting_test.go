package main

import (
	"encoding/json"
	"testing"
)

func TestAccountingResizeMatchesNameAndPreservesOverhead(t *testing.T) {
	cases := []struct {
		name, spec, status string
		want               int64
	}{
		{"reversed names", `{"containers":[{"name":"a","resources":{"requests":{"cpu":"500m"}}},{"name":"b","resources":{"requests":{"cpu":"2"}}}]}`, `{"containerStatuses":[{"name":"b","resources":{"requests":{"cpu":"2"}}},{"name":"a","resources":{"requests":{"cpu":"500m"}}}]}`, 2500},
		{"pod request plus overhead", `{"containers":[{"name":"a","resources":{"requests":{"cpu":"500m"}}}],"resources":{"requests":{"cpu":"2"}},"overhead":{"cpu":"100m"}}`, `{}`, 2100},
		{"restartable init resize", `{"containers":[{"name":"a","resources":{"requests":{"cpu":"500m"}}}],"initContainers":[{"name":"side","restartPolicy":"Always","resources":{"requests":{"cpu":"250m"}}}]}`, `{"initContainerStatuses":[{"name":"side","resources":{"requests":{"cpu":"500m"}}}]}`, 1000},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			var row pod
			if err := json.Unmarshal([]byte(`{"spec":`+c.spec+`,"status":`+c.status+`}`), &row); err != nil {
				t.Fatal(err)
			}
			if got, ok := effectiveRequests(row); !ok || got.CPU != c.want {
				t.Fatalf("CPU = %v, ok=%v want %d", got.CPU, ok, c.want)
			}
		})
	}
}

func TestAccountingDropsPartialNodeAndGPUInventory(t *testing.T) {
	spec := func(cpu string) pod {
		var p pod
		raw := `{"metadata":{"namespace":"lab","uid":"uid","labels":{"lab.example/managed-by":"lab-runtime","app":"lab-training","lab.example/training-phase":"train","lab.example/training-id":"train"}},"spec":{"nodeName":"node","containers":[{"name":"x","resources":{"requests":{"cpu":"` + cpu + `","nvidia.com/gpu":"1"}}}]}}`
		if err := json.Unmarshal([]byte(raw), &p); err != nil {
			t.Fatal(err)
		}
		return p
	}
	one := spec("1")
	totals, gpus, err := podAllocations([]pod{one})
	if err != nil || totals["node"].GPU != 1 || len(gpus["node"]) != 1 || gpus["node"][0].TrainingID != "train" {
		t.Fatalf("allocation: %v %v %v", totals, gpus, err)
	}
	for _, raw := range []string{"invalid", "9007199254740991m"} {
		totals, gpus, err := podAllocations([]pod{one, spec(raw)})
		if err == nil || totals != nil || gpus != nil {
			t.Errorf("partial allocation for %q: %v %v %v", raw, totals, gpus, err)
		}
	}
}
