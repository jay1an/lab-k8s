// Compiled only by the isolated catalogue overlay. This fixture intentionally
// uses an invented device and digest, never available in a release binary.
package store_test

import (
	"encoding/json"
	"fmt"
	"os"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestTrainingExpansion(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	x.hardware(8)
	x.spec.GPUTypeID, x.spec.Environment = "fixture-80gb", "fixture-pytorch"
	x.spec.MinGPUMemoryGiB = 79
	x.check(x.st.RegisterTrainingTypes(x.ctx))
	writePlan := func(name string, p *model.TrainingPlan) {
		t.Helper()
		data, err := json.Marshal(p)
		x.check(err)
		x.check(os.WriteFile(os.Getenv("LAB_FIXTURE_PLANS")+"/"+name+".json", data, 0600))
	}
	node := func(i int, n map[string]any) {
		name := fmt.Sprintf("lab-eight-%02d", i+1)
		n["name"], n["physical_gpu_count"] = name, 8
		n["allocatable"].(map[string]any)["gpu_cards"] = 8
		labels := n["labels"].(map[string]any)
		labels["kubernetes.io/hostname"], labels["lab.example/gpu-model"] = name, "Fixture-80"
		cards := []any{}
		for j := 0; j < 8; j++ {
			cards = append(cards, map[string]any{"uuid": uuid.NewString(), "model": "Fixture 80",
				"memory_total_bytes": int64(81000) << 20, "details": map[string]any{
					"driver": "580.178.04", "driver_cuda": "13.0", "compute_capability": "9.0"}})
		}
		n["gpu_devices"] = cards
	}

	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("training without approval")
	}
	grant := x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &grant.ID
	x.submit()
	writePlan("prepare", x.poll("preparing"))
	report := x.bind("prepare")
	report.Event, report.ExitCode, report.Contract = "completed", new(int), "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	x.report(report)
	x.poll("stopping")
	report.Event = "retired"
	x.report(report)

	// Eight cards distributed across two machines cannot satisfy an
	// eight-process local job. No charge while waiting.
	x.observe([]int{4, 4}, node)
	x.poll("")
	j, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if j.Reason != "waiting_for_node" || j.Placement != nil || j.QueueShortfall == nil || j.QueueShortfall.Cards != 4 {
		t.Fatal("split capacity", j.Reason)
	}
	usage := func(expected int64) {
		t.Helper()
		account, err := x.st.GetAccount(x.ctx, x.owner)
		x.check(err)
		if account.Usage.GPUStandard != expected || account.Usage.GPUPremium != 0 {
			t.Fatal(account.Usage)
		}
	}
	usage(0)

	x.observe([]int{4, 0}, node)
	p := x.poll("starting")
	if p.Placement == nil || p.Placement.Node != "lab-eight-02" || p.Spec.Cards() != 8 ||
		p.GrantID == nil || *p.GrantID != grant.ID {
		t.Fatal("wrong node, count or grant")
	}
	writePlan("train", p)
	usage(8)
	job, pod := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Event: "bound", Phase: "train", JobUID: &job})
	r := model.TrainingReport{Event: "running", Phase: "train", JobUID: &job, PodUID: &pod, Node: p.Placement.Node}
	x.report(r)
	_, err = x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	usage(8)
	r.Node, r.Event = "", "retired"
	x.report(r)
	usage(0)

	// Same model and same eight-card total. Only an explicit two-host
	// request may use the two 4-card slots. A driver mismatch on either
	// host must not spend the new approval or reserve the first host.
	x.spec.NodeCount, x.spec.CPU, x.spec.MemoryGiB = 2, 2, 4
	grant = x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &grant.ID
	x.submit()
	x.poll("preparing")
	report = x.bind("prepare")
	report.Event, report.ExitCode, report.Contract = "completed", new(int), "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	x.report(report)
	x.poll("stopping")
	report.Event = "retired"
	x.report(report)
	x.observe([]int{4, 4}, func(i int, n map[string]any) {
		node(i, n)
		if i == 1 {
			for _, gpu := range n["gpu_devices"].([]any) {
				gpu.(map[string]any)["details"].(map[string]any)["driver"] = "580.190.00"
			}
		}
	})
	x.poll("")
	usage(0)
	x.observe([]int{4, 4}, node)
	pair := x.poll("starting")
	if pair.Placement == nil || pair.Pair == nil || pair.Placement.Peer == nil ||
		pair.Placement.Node != "lab-eight-01" || pair.Placement.Peer.Node != "lab-eight-02" ||
		pair.GrantID == nil || *pair.GrantID != grant.ID {
		t.Fatal("wrong group or approval")
	}
	usage(8)
	writePlan("pair", pair)
	job, pod = uuid.New(), uuid.New()
	x.report(model.TrainingReport{Event: "bound", Phase: "train", JobUID: &job})
	r = model.TrainingReport{Event: "running", Phase: "train", JobUID: &job, PodUID: &pod,
		Node: pair.Placement.Node, LeaderIP: "172.20.1.24"}
	peer := x.report(r)
	if peer.Status != "starting" || peer.Pair.LeaderIP != r.LeaderIP {
		t.Fatal("peer not staged")
	}
	writePlan("peer", peer)
	_, err = x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	x.report(model.TrainingReport{Phase: "train", Event: "retired", NodeRank: 1})
	usage(8)
	r.Node, r.Event, r.LeaderIP = "", "retired", ""
	x.report(r)
	usage(0)
}
