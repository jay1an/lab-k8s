package store_test

import (
	"strconv"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

// Bind one card in a real reservation. A separate owner has a prepared DDP
// job waiting for two cards on the same machine.
func TestGPUWaitOnlyForHelpfulRelease(t *testing.T) {
	x := training(t)
	x.hardware(2)
	x.sql(`UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, x.owner)
	x.observe([]int{0}, nil)
	admin := uuid.New()
	_, err := x.st.EnsureSubject(x.ctx, admin, "reminder-admin", "")
	x.check(err)
	owner, ws := gpuUserWithGrant(t, x.st, admin, 1, model.TrainingGPU), uuid.New()
	spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30, GPUStandard: 1, GPUTypeID: model.TrainingGPU}
	r, decision := admitFull(t, x.st, owner, ws, x.tpl, spec, uuid.New(), "create")
	if !decision.Allow {
		t.Fatal(decision.Err)
	}
	b, err := x.st.RegisterBindingRevision(x.ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: owner,
		TemplateID: x.tpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(owner), Pool: model.PoolGPUStandard,
		Spec: spec, ReservationID: r.ID, BuildID: r.BuildID, RegisteredAt: x.now})
	x.check(err)
	_, err = x.st.CommitReservation(x.ctx, r.ID, *r.BuildID, ws, x.now)
	x.check(err)
	x.queue()
	pod := uuid.NewString()
	observe := func(used int, memory int64) {
		t.Helper()
		x.now = x.now.Add(29 * time.Second)
		x.observe([]int{used}, func(_ int, n map[string]any) {
			n["gpu_pods"] = []any{map[string]any{"pod_uid": pod, "node": n["name"], "namespace": b.Namespace,
				"workspace_id": ws, "build_id": r.BuildID, "spec_revision": strconv.FormatInt(r.SpecRevision, 10),
				"reservation_id": r.ID, "gpu_cards": 1}}
			devices := n["gpu_devices"].([]any)
			dev := devices[0].(map[string]any)
			dev["uuid"], dev["memory_used_bytes"], dev["utilization_percent"] = "card-1", memory, 1
			devices[1].(map[string]any)["uuid"] = "card-2"
			second := map[string]any{"gpu_uuid": "card-2", "allocation": "unallocated"}
			if used == 2 {
				second["allocation"] = "allocated"
				second["pod"] = map[string]any{"namespace": "another", "uid": "another"}
			}
			n["gpu_assignment"] = map[string]any{"observed_at": x.now, "status": "fresh", "items": []any{
				map[string]any{"gpu_uuid": "card-1", "allocation": "allocated", "pod": map[string]any{"namespace": b.Namespace, "uid": pod}},
				second,
			}}
		})
	}
	check := func(binding *model.WorkspaceBinding, want bool) {
		t.Helper()
		got, err := x.st.WorkspaceGPUWait(x.ctx, binding, x.now)
		x.check(err)
		if got != want {
			t.Fatalf("want release hint %t, got %t", want, got)
		}
	}
	observe(1, 0)
	x.poll("")
	for i := 0; i < 39; i++ {
		observe(1, 0)
	}
	check(b, false)
	observe(1, 0)
	check(b, true)
	x.capacity(1, 1)
	another := *b
	another.CoderUserID = x.owner
	check(&another, false)
	another = *b
	newBuild := uuid.New()
	another.BuildID = &newBuild
	check(&another, false)
	observe(2, 0) // Giving up this card would not make a pair.
	check(b, false)
	observe(1, 0)
	check(b, true)
	x.sql(`UPDATE training_jobs SET reason='waiting_for_quota' WHERE id=$1`, x.id)
	check(b, false)
	x.sql(`UPDATE training_jobs SET reason='waiting_for_gpu' WHERE id=$1`, x.id)
	observe(1, 1<<30) // even one sample interrupts the low-memory span
	check(b, false)
	observe(1, 0)
	check(b, false)
	for i := 0; i < 40; i++ {
		observe(1, 0)
	}
	check(b, true)
	_, err = x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	check(b, false)
	x.capacity(1, 1)
}
