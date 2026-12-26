package store_test

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestTrainingWaitMatchesPlacementCapacity(t *testing.T) {
	x := training(t)
	x.hardware(1)
	x.spec.CPU, x.spec.MemoryGiB = 4, 8
	x.queue()
	assertQueued := func(reason string) {
		t.Helper()
		x.poll("")
		j, err := x.st.TrainingByID(x.ctx, x.owner, x.id)
		x.check(err)
		if j.Reason != reason || j.Status != "queued" || j.QueuedAt == nil || j.StartedAt != nil || j.Placement != nil {
			t.Fatalf("wanted %s; got %+v", reason, j)
		}
	}
	assertQueued("waiting_for_inventory")
	x.observe([]int{2, 2}, nil)
	assertQueued("waiting_for_gpu")
	for _, test := range []struct {
		cpu, gib [2]int
		reason   string
	}{
		{[2]int{3, 3}, [2]int{8, 9}, "waiting_for_node_cpu"},
		{[2]int{4, 5}, [2]int{5, 7}, "waiting_for_node_memory"},
		{[2]int{3, 4}, [2]int{8, 7}, "waiting_for_node_resources"},
		{[2]int{0, 1}, [2]int{0, 7}, "waiting_for_node_resources"},
	} {
		x.observe([]int{1, 1}, func(i int, row map[string]any) {
			row["allocated"] = map[string]any{"gpu_cards": 1, "cpu_millis": 8000 - 1000*test.cpu[i],
				"memory_bytes": (32 - test.gib[i]) << 30}
		})
		x.capacity(2, 1)
		assertQueued(test.reason)
		x.balance(0, 0, 2)
		opts, err := x.st.TrainingOptions(x.ctx, x.now)
		x.check(err)
		raw, err := json.Marshal(opts)
		x.check(err)
		if strings.Contains(string(raw), "lab-t4-") || len(opts[0].Slots) != 2 {
			t.Fatalf("invalid capacity shape: %s", raw)
		}
		for _, slot := range opts[0].Slots {
			if slot.Cards != 1 || slot.CPU >= 4 && slot.MemoryGiB >= 8 {
				t.Fatalf("combined resources from different hosts: %+v", slot)
			}
		}
	}
	x.observe([]int{1, 1}, func(i int, row map[string]any) {
		if i == 0 {
			row["allocated"] = map[string]any{"gpu_cards": 1, "cpu_millis": 4001, "memory_bytes": 24 << 30}
		}
	})
	p := x.poll("starting")
	if p.Placement == nil || p.Placement.Node != "lab-t4-02" || p.Reason != "" {
		t.Fatalf("incorrect placement: %+v", p)
	}
	x.balance(4000, 1, 1)
}
