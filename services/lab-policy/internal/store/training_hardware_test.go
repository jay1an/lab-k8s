package store_test

import (
	"encoding/json"
	"fmt"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func (x *trainingTest) hardware(cards int) {
	x.spec.GPUCount = &cards
	x.spec.Environment = model.DefaultTrainingEnvironment
	if cards > 1 {
		x.spec.Launcher = "torchrun"
	}
	x.sql(`UPDATE gpu_types SET observed_at=NULL,training_nodes=NULL,external_occupied=0`)
}

func (x *trainingTest) observe(used []int, edit func(int, map[string]any)) {
	x.Helper()
	x.now = x.now.Add(time.Second)
	var snap map[string]any
	var nodes []any
	for i, count := range used {
		name := fmt.Sprintf("lab-t4-%02d", i+1)
		labels, devices := r35Good(x.now, 2)
		labels["lab.example/pool"] = "gpu-standard"
		labels["kubernetes.io/hostname"] = name
		for _, dev := range devices {
			dev["details"] = map[string]any{"driver": "580.178.04", "driver_cuda": "13.0", "compute_capability": "7.5"}
		}
		x.check(json.Unmarshal(r35Snapshot(x.now, labels, devices), &snap))
		node := snap["nodes"].([]any)[0].(map[string]any)
		node["name"] = name
		node["allocated"] = map[string]any{"gpu_cards": count, "cpu_millis": 500, "memory_bytes": 512 << 20}
		node["allocatable"] = map[string]any{"gpu_cards": 2, "cpu_millis": 8000, "memory_bytes": 32 << 30}
		node["sources"] = map[string]any{"gpu_telemetry": snap["sources"].(map[string]any)["inventory"]}
		if edit != nil {
			edit(i, node)
		}
		nodes = append(nodes, node)
	}
	snap["nodes"] = nodes
	raw, err := json.Marshal(snap)
	x.check(err)
	_, err = x.st.RefreshGPUFromSnapshot(x.ctx, raw, x.now)
	x.check(err)
}

func (x *trainingTest) capacity(free, largest int) {
	x.Helper()
	opts, err := x.st.TrainingOptions(x.ctx, x.now)
	x.check(err)
	if len(opts) != 1 || (free < 0 && opts[0].Available != nil) || (free >= 0 && (opts[0].Available == nil || *opts[0].Available != free || *opts[0].MaxFreeOnNode != largest)) {
		b, _ := json.Marshal(opts)
		x.Fatalf("capacity want %d/%d got %s", free, largest, b)
	}
}

func TestTrainingDDPGrantAndInventory(t *testing.T) {
	x := training(t)
	x.hardware(2)
	// Report both T4 nodes before requesting extra capacity. Neither node
	// has to be idle when the approval is issued.
	x.observe([]int{1, 2}, nil)
	x.capacity(1, 1)
	// No silent downgrade to the one-card allowance.
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("exceeded base")
	}
	admin := uuid.New()
	_, err := x.st.EnsureSubject(x.ctx, admin, "training-admin", "")
	x.check(err)
	req, _, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard,
		GPUScope: "tier_extra", Spec: model.Spec{GPUStandard: 1}, DurationSeconds: 3600, Reason: "training", Now: x.now})
	x.check(err)
	_, g, err := x.st.ApproveRequest(x.ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 1, ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Reason: "ok", Now: x.now})
	x.check(err)
	x.queue()
	x.observe([]int{1, 1}, nil)
	x.capacity(2, 1)
	x.poll("")
	waiting, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if waiting.Reason != "waiting_for_node" || waiting.Placement != nil || waiting.QueueShortfall == nil || waiting.QueueShortfall.Cards != 1 {
		t.Fatal(waiting)
	}
	x.balance(0, 0, 2)
	x.observe([]int{0, 0}, nil)
	x.capacity(4, 2)
	p := x.poll("starting")
	if p.Extra != 1 || p.GrantID == nil || *p.GrantID != g.ID || p.Placement == nil || p.Placement.Node != "lab-t4-01" || p.Placement.Confirmed {
		t.Fatal(p)
	}
	x.balance(1000, 2, 2)
	x.capacity(2, 2)
	job, pod := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Event: "bound", Phase: "train", JobUID: &job})
	r := model.TrainingReport{Event: "running", Phase: "train", JobUID: &job, PodUID: &pod, Node: "lab-t4-02"}
	if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, r, x.now); err == nil {
		t.Fatal("accepted wrong placement")
	}
	r.Node = "lab-t4-01"
	if !x.report(r).Placement.Confirmed {
		t.Fatal("node missing")
	}
	evidence := func(i int, n map[string]any) {
		if i == 0 {
			n["gpu_pods"] = []any{map[string]any{"training_id": x.id, "node": n["name"], "pod_uid": pod, "namespace": model.NamespaceFor(x.owner), "gpu_cards": 2}}
		}
	}
	x.observe([]int{2, 0}, evidence)
	x.balance(1000, 2, 2)
	x.capacity(2, 2)
	// A different Pod must not receive the same accounting credit.
	real := pod
	pod = uuid.New()
	x.observe([]int{2, 0}, evidence)
	x.balance(1000, 2, 0)
	pod = real
	x.observe([]int{2, 0}, evidence)
	x.confirmTrainingRevocation(g.ID, admin, x.now)
	if x.poll("stopping").Outcome != "cancelled" {
		t.Fatal("grant still active")
	}
	x.balance(1000, 2, 2)
	r.Node, r.Event = "", "retired"
	x.report(r)
	x.balance(0, 0, 4)
	x.observe([]int{0, 0}, nil)
	x.capacity(4, 2)
	history, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if history.Placement == nil || !history.Placement.Confirmed || history.Placement.CUDA != "12.8" || history.Placement.DriverCUDA != "13.0" || history.Spec.Cards() != 2 {
		t.Fatal(history)
	}
}

func TestTrainingSinglePacksAndRejectsStale(t *testing.T) {
	x := training(t)
	x.hardware(1)
	x.queue()
	x.observe([]int{0, 1}, func(i int, n map[string]any) {
		if i == 0 {
			delete(n, "sources")
		} else {
			n["gpu_devices"].([]any)[0].(map[string]any)["details"].(map[string]any)["driver_cuda"] = "12.7"
		}
	})
	x.capacity(-1, 0)
	x.poll("")
	x.observe([]int{0, 1}, nil)
	x.capacity(3, 2)
	x.now = x.now.Add(6 * time.Minute)
	x.capacity(-1, 0)
	x.poll("")
	x.observe([]int{0, 1}, nil)
	p := x.poll("starting")
	if p.Placement == nil || p.Placement.Node != "lab-t4-02" {
		t.Fatal(p)
	}
	x.capacity(2, 2)
}

// A double-card Python job starts the script just once. Its resource lifecycle
// is identical to DDP: hold both cards until the matching retirement report.
func TestTrainingPairRetirement(t *testing.T) {
	for _, outcome := range []string{"cancelled", "failed", "timed_out"} {
		t.Run(outcome, func(t *testing.T) {
			x := training(t)
			x.hardware(2)
			x.spec.Minutes = 1
			x.spec.Launcher = "python"
			x.sql(`UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, x.owner)
			x.queue()
			x.observe([]int{0, 0}, func(i int, n map[string]any) {
				if i == 0 {
					n["allocated"].(map[string]any)["cpu_millis"] = 7500
				}
			})
			p := x.poll("starting")
			if p.Placement == nil || p.Placement.Node != "lab-t4-02" || p.Spec.Launcher != "python" {
				t.Fatal("must select a host with enough CPU and both cards", p)
			}
			job, pod := uuid.New(), uuid.New()
			x.report(model.TrainingReport{Event: "bound", Phase: "train", JobUID: &job})
			r := model.TrainingReport{Event: "running", Phase: "train", JobUID: &job, PodUID: &pod, Node: p.Placement.Node}
			x.report(r)
			switch outcome {
			case "cancelled":
				_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
				x.check(err)
			case "failed":
				r.Event, r.Reason = "failed", "oom"
				x.report(r)
			case "timed_out":
				x.now = x.now.Add(61 * time.Second)
			}
			if p := x.poll("stopping"); p.Outcome != outcome {
				t.Fatal(p)
			}
			x.balance(1000, 2, 2)
			r.Event, r.Reason, r.Node = "retired", "", ""
			foreign := r
			other := uuid.New()
			foreign.PodUID = &other
			if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, foreign, x.now); err == nil {
				t.Fatal("unexpected Pod retired the pair")
			}
			x.balance(1000, 2, 2)
			for i := 0; i < 2; i++ {
				if done := x.report(r); done.Status != outcome || done.Placement == nil || !done.Placement.Confirmed {
					t.Fatal(done)
				}
				x.balance(0, 0, 4)
			}
			x.poll("")
		})
	}
}

func TestTrainingConcurrentDoublePlacement(t *testing.T) {
	x := training(t)
	x.hardware(2)
	x.sql(`UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, x.owner)
	x.queue()
	// Queue a second eligible owner against the same pair and one spare.
	id, owner := uuid.New(), uuid.New()
	_, err := x.st.EnsureSubject(x.ctx, owner, "second", "")
	x.check(err)
	readyHome(t, x.st, owner)
	x.sql(`UPDATE homes SET initialized=true,backend_kind='longhorn',storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io',
        namespace=$2,volume_name=$3,enforce='longhorn' WHERE coder_user_id=$1`, owner, model.NamespaceFor(owner), "pvc-"+uuid.NewString())
	x.sql(`UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, owner)
	x.scope.Owners[owner] = true
	x.sql(`INSERT INTO training_jobs(id,owner_id,request_key,spec,posix_uid,volume_name,contract,status,created_at,updated_at,ready_at)
        SELECT $2,$3,$2,spec,h.uid,h.volume_name,contract,'queued',t.created_at,t.updated_at,t.ready_at
        FROM training_jobs t JOIN homes h ON h.coder_user_id=$3 WHERE t.id=$1`, x.id, id, owner)
	x.observe([]int{0, 1}, nil)
	var wg sync.WaitGroup
	for i := 0; i < 6; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			plans, err := x.st.PollTraining(x.ctx, x.scope, x.now)
			if err != nil || len(plans) != 1 || plans[0].Placement == nil || plans[0].Placement.Node != "lab-t4-01" {
				t.Errorf("plans %v %v", plans, err)
			}
		}()
	}
	wg.Wait()
	x.capacity(1, 1)
	// A refresh without either Pod must still preserve the first hold.
	x.observe([]int{0, 1}, nil)
	x.capacity(1, 1)
	x.observe([]int{0, 0}, nil)
	plans, err := x.st.PollTraining(x.ctx, x.scope, x.now)
	x.check(err)
	if len(plans) != 2 || plans[0].Placement.Node == plans[1].Placement.Node {
		t.Fatal(plans)
	}
	x.capacity(0, 0)
}
