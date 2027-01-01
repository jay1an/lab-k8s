package store_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/model"
)

func TestTrainingWaitMatchesPlacementCapacity(t *testing.T) {
	x := training(t)
	x.hardware(1)
	x.spec.CPU, x.spec.MemoryGiB = 4, 8
	x.queue()
	assertQueued := func(reason string, expected *model.QueueShortfall) {
		t.Helper()
		x.poll("")
		j, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
		x.check(err)
		if (expected == nil) != (j.QueueShortfall == nil) || expected != nil && *expected != *j.QueueShortfall {
			t.Fatalf("%s wanted gap %+v; got %+v", reason, expected, j.QueueShortfall)
		}
		if j.Reason != reason || j.Status != "queued" || j.QueuedAt == nil || j.StartedAt != nil || j.Placement != nil {
			t.Fatalf("wanted %s; got %+v", reason, j)
		}
	}
	assertQueued("waiting_for_inventory", nil)
	x.observe([]int{2, 2}, nil)
	assertQueued("waiting_for_gpu", &model.QueueShortfall{Cards: 1})
	for _, test := range []struct {
		cpu, gib [2]int
		reason   string
		gap      model.QueueShortfall
	}{
		{[2]int{3, 3}, [2]int{8, 9}, "waiting_for_node_cpu", model.QueueShortfall{CPU: 1}},
		{[2]int{4, 5}, [2]int{5, 7}, "waiting_for_node_memory", model.QueueShortfall{MemoryGiB: 1}},
		{[2]int{3, 4}, [2]int{8, 7}, "waiting_for_node_resources", model.QueueShortfall{MemoryGiB: 1}},
		{[2]int{0, 1}, [2]int{0, 7}, "waiting_for_node_resources", model.QueueShortfall{CPU: 3, MemoryGiB: 1}},
	} {
		x.observe([]int{1, 1}, func(i int, row map[string]any) {
			row["allocated"] = map[string]any{"gpu_cards": 1, "cpu_millis": 8000 - 1000*test.cpu[i],
				"memory_bytes": (32 - test.gib[i]) << 30}
		})
		x.capacity(2, 1)
		assertQueued(test.reason, &test.gap)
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

func TestTrainingWaitDeadlineAndSnapshot(t *testing.T) {
	x := training(t)
	x.hardware(1)
	x.queue()
	// A long CPU prepare can leave considerably less than 24h to queue.
	x.sql(`UPDATE training_jobs SET created_at=created_at-interval '3 minutes' WHERE id=$1`, x.id)
	x.observe([]int{2, 2}, nil)
	x.poll("")
	read := func(now time.Time) *model.TrainingJob {
		t.Helper()
		j, err := x.st.TrainingByID(x.ctx, x.owner, x.id, now)
		x.check(err)
		return j
	}
	j := read(x.now)
	cutoff := j.CreatedAt.Add(24 * time.Hour)
	if j.QueuedAt == nil || !j.QueuedAt.After(j.CreatedAt) || j.QueueExpiresAt == nil || !j.QueueExpiresAt.Equal(cutoff) ||
		j.ApprovalExpiresAt != nil || j.QueueShortfall == nil || j.QueueShortfall.Cards != 1 || j.Deadline != nil {
		t.Fatalf("deadline or capacity incorrect: %+v", j)
	}
	if read(x.now.Add(11*time.Minute)).QueueShortfall != nil {
		t.Fatal("stale inventory exposed a number")
	}
	x.observe([]int{0, 0}, nil)
	if read(x.now).QueueShortfall != nil {
		t.Fatal("refreshed capacity contradicts last poll")
	}
	rows, err := x.st.TrainingHistory(x.ctx, x.owner)
	x.check(err)
	if len(rows) != 1 || rows[0].QueueExpiresAt == nil || !rows[0].QueueExpiresAt.Equal(cutoff) || rows[0].QueueShortfall != nil {
		t.Fatal("history requires only the stable deadline")
	}
	x.now = cutoff.Add(-time.Microsecond)
	x.poll("")
	if read(x.now).Status != "queued" {
		t.Fatal("expired before queue limit")
	}
	x.now = cutoff
	x.poll("")
	j = read(x.now)
	if j.Status != "timed_out" || j.Reason != "queue_timeout" || j.QueueExpiresAt != nil || j.QueueShortfall != nil || j.QueuedAt != nil {
		t.Fatal("timeout and display diverged", j)
	}
}

func TestTrainingWaitDistributedBudget(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	x.hardware(4)
	x.spec.NodeCount, x.spec.CPU, x.spec.MemoryGiB = 2, 2, 8
	grant := x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &grant.ID
	x.queue()
	// Host A has surplus CPU and host B has surplus RAM. Neither surplus
	// can be moved to the other host. One card on B is busy.
	update := func(busy int) {
		x.observe([]int{0, busy}, func(i int, node map[string]any) {
			allocated := node["allocated"].(map[string]any)
			if i == 0 {
				allocated["memory_bytes"] = int64(30) << 30
			} else {
				allocated["cpu_millis"] = 7500
			}
		})
		x.poll("")
		job, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
		x.check(err)
		gap := model.QueueShortfall{Cards: busy, CPU: 1, MemoryGiB: 2}
		if job.QueueShortfall == nil || *job.QueueShortfall != gap || job.ApprovalExpiresAt == nil ||
			!job.ApprovalExpiresAt.Equal(grant.ValidUntil) || job.QueueExpiresAt == nil || !job.QueueExpiresAt.After(grant.ValidUntil) {
			t.Fatalf("want %+v and separate start window; got %+v %+v", gap, job, job.QueueShortfall)
		}
		raw, err := json.Marshal(job)
		x.check(err)
		if strings.Contains(string(raw), "lab-t4-") || job.Placement != nil || job.Status != "queued" {
			t.Fatal("wait disclosed a placement", string(raw))
		}
	}
	update(1)
	update(0)
	grants, err := x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	if len(grants) != 1 || grants[0].UsesConsumed != 0 {
		t.Fatal("wait spent an approval")
	}
	x.observe([]int{0, 0}, nil)
	x.poll("starting")
	job, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if job.QueueShortfall != nil || job.ApprovalExpiresAt != nil || job.QueueExpiresAt != nil || job.Deadline == nil {
		t.Fatal("dispatched task retained queue details", job)
	}
}
