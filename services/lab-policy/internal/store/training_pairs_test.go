package store_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func trainingGroup(t *testing.T) (*trainingTest, uuid.UUID) {
	t.Helper()
	x, admin := managedTraining(t, "approval")
	x.hardware(4)
	x.spec.NodeCount, x.spec.CPU, x.spec.MemoryGiB = 2, 2, 4
	grant := x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &grant.ID
	x.queue()
	// One host occupied: never reserve the free half of the pair.
	x.observe([]int{0, 1}, nil)
	x.poll("")
	opts, err := x.st.TrainingOptions(x.ctx, x.now)
	x.check(err)
	if len(opts[0].Pairs) != 1 || len(opts[0].Pairs[0].Slots) != 0 {
		t.Fatal("fragmented pair marked free", opts)
	}
	x.balance(0, 0, 3)
	grants, err := x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	if grants[0].UsesConsumed != 0 {
		t.Fatal("waiting spent the approval")
	}
	x.observe([]int{0, 0}, nil)
	opts, err = x.st.TrainingOptions(x.ctx, x.now)
	x.check(err)
	if len(opts[0].Pairs) != 1 || len(opts[0].Pairs[0].Slots) != 1 || opts[0].Pairs[0].Cards != 4 || *opts[0].MaxFreeOnNode != 2 {
		t.Fatal(opts)
	}
	p := x.poll("starting")
	if p.Pair == nil || p.Placement == nil || p.Placement.Peer == nil || p.Placement.Node == p.Placement.Peer.Node {
		t.Fatal(p)
	}
	x.balance(2000, 4, 0)
	return x, grant.ID
}

func TestTrainingGroupLifetimes(t *testing.T) {
	x, _ := trainingGroup(t)
	leader, worker, pod, other := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	reject := func(r model.TrainingReport) {
		t.Helper()
		if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, r, x.now); err == nil {
			t.Fatal("accepted invalid identity", r)
		}
	}
	bind := model.TrainingReport{Phase: "train", Event: "bound", JobUID: &worker, NodeRank: 1}
	reject(bind)
	x.report(model.TrainingReport{Phase: "train", Event: "bound", JobUID: &leader})
	start := x.now
	a := model.TrainingReport{Phase: "train", Event: "running", JobUID: &leader, PodUID: &pod, Node: "lab-t4-01", LeaderIP: "172.20.1.22",
		GPUInterval: &model.GPUInterval{StartedAt: start}, LogTail: "coordinator"}
	bad := a
	bad.LeaderIP = "1.1.1.1"
	reject(bad)
	if p := x.report(a); p.Status != "starting" {
		t.Fatal("peer not yet ready")
	}
	bad = a
	bad.LeaderIP = "172.20.1.23"
	reject(bad)
	bad = bind
	bad.JobUID = &leader
	reject(bad)
	x.report(bind)
	x.now = x.now.Add(10 * time.Second)
	bstart := x.now
	b := model.TrainingReport{Phase: "train", Event: "running", NodeRank: 1, JobUID: &worker, PodUID: &other, Node: "lab-t4-02",
		GPUInterval: &model.GPUInterval{StartedAt: bstart}, LogTail: "worker"}
	bad = b
	bad.Node = a.Node
	reject(bad)
	bad = b
	bad.PodUID = a.PodUID
	reject(bad)
	p := x.report(b)
	if p.Status != "running" || !p.Placement.Confirmed || !p.Placement.Peer.Confirmed {
		t.Fatal("not running", p)
	}
	j, err := x.st.TrainingByID(x.ctx, x.owner, x.id)
	x.check(err)
	if len(j.NodeLogs) != 2 || j.NodeLogs[0].Node != a.Node || j.NodeLogs[0].LogTail != a.LogTail ||
		j.NodeLogs[1].Node != b.Node || j.NodeLogs[1].LogTail != b.LogTail {
		t.Fatal("incorrect host logs")
	}
	history, err := x.st.TrainingHistory(x.ctx, x.owner)
	x.check(err)
	if len(history) != 1 || history[0].NodeLogs != nil {
		t.Fatal("node logs in history list")
	}
	if _, err = x.st.TrainingByID(x.ctx, uuid.New(), x.id); err == nil {
		t.Fatal("another owner read logs")
	}
	raw, _ := json.Marshal(j)
	if !strings.Contains(j.LogTail, "coordinator") || !strings.Contains(j.LogTail, "worker") ||
		strings.Contains(string(raw), other.String()) || strings.Contains(string(raw), a.LeaderIP) {
		t.Fatal("group log or privacy", string(raw))
	}
	var n, cards int
	x.check(x.st.Pool().QueryRow(x.ctx, `SELECT count(DISTINCT pod_uid),sum(cards) FROM training_allocations WHERE id=$1`, x.id).Scan(&n, &cards))
	if n != 2 || cards != 4 {
		t.Fatal("wrong pod counts", n, cards)
	}
	x.now = x.now.Add(50 * time.Second)
	a.Event, b.Event = "completed", "completed"
	a.ExitCode, b.ExitCode = new(int), new(int)
	a.GPUInterval.FinishedAt, b.GPUInterval.FinishedAt = &x.now, &x.now
	x.report(a)
	if p = x.report(a); p.Status != "running" {
		t.Fatal("duplicate finish closed group")
	}
	if p = x.report(b); p.Status != "stopping" || p.Outcome != "succeeded" {
		t.Fatal("not both complete", p.Status)
	}
	var nodes, ranks, seconds int
	x.check(x.st.Pool().QueryRow(x.ctx, `SELECT max(r.node_count),count(distinct s.node_rank),
      sum(extract(epoch from s.ended_at-s.started_at)*r.cards/r.node_count)
      FROM gpu_credit_runs r JOIN gpu_credit_spans s USING(source,run_id) WHERE run_id=$1`, x.id).Scan(&nodes, &ranks, &seconds))
	if nodes != 2 || ranks != 2 || seconds != 220 {
		t.Fatal("credit projection", nodes, ranks, seconds)
	}
	x.balance(2000, 4, 0)
	r := model.TrainingReport{Phase: "train", Event: "retired", NodeRank: 1, JobUID: &worker, PodUID: &other}
	x.report(r)
	x.report(r)
	x.balance(2000, 4, 0)
	p = x.report(model.TrainingReport{Phase: "train", Event: "retired", JobUID: &leader, PodUID: &pod})
	if p.Status != "succeeded" {
		t.Fatal(p.Status)
	}
	x.balance(0, 0, 4)
	if _, err = x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("approval reused")
	}
}

func TestGroupCancellationAndFailedBootstrap(t *testing.T) {
	for _, cancel := range []bool{true, false} {
		x, _ := trainingGroup(t)
		if cancel {
			_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
			x.check(err)
		} else {
			x.report(model.TrainingReport{Phase: "train", Event: "failed", Reason: "schedule_failed"})
		}
		r := model.TrainingReport{Phase: "train", Event: "retired"}
		x.report(r)
		x.balance(2000, 4, 0)
		r.NodeRank = 1
		p := x.report(r)
		if cancel && p.Status != "cancelled" || !cancel && p.Status != "failed" {
			t.Fatal("incorrect group outcome", p.Status)
		}
		x.balance(0, 0, 4)
	}
}

func TestTrainingGroupCannotHoldCardsWithoutPeer(t *testing.T) {
	x, _ := trainingGroup(t)
	job, pod := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Phase: "train", Event: "bound", JobUID: &job})
	x.report(model.TrainingReport{Phase: "train", Event: "running", JobUID: &job, PodUID: &pod, Node: "lab-t4-01", LeaderIP: "172.20.1.22"})
	x.now = x.now.Add(119 * time.Second)
	x.poll("starting")
	x.now = x.now.Add(time.Second)
	p := x.poll("stopping")
	if p.Reason != "schedule_failed" || p.Outcome != "failed" {
		t.Fatal(p)
	}
	x.report(model.TrainingReport{Phase: "train", Event: "retired", NodeRank: 1})
	x.balance(2000, 4, 0)
	x.report(model.TrainingReport{Phase: "train", Event: "retired", JobUID: &job, PodUID: &pod})
	x.balance(0, 0, 4)
}

func TestPartialTrainingApprovalOnlyOffersCertifiedSizes(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	x.hardware(4)
	request, _, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{
		SubjectID: x.owner, Pool: model.PoolGPUStandard, GPUScope: model.TrainingGrant,
		Spec: model.Spec{GPUStandard: 4}, DurationSeconds: 300, Reason: "distributed", Now: x.now})
	x.check(err)
	in := store.ApproveInput{RequestID: request.ID, ActorID: admin, GPUCount: 3, RunSeconds: 300,
		ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Now: x.now, Reason: "partial"}
	if _, _, err = x.st.ApproveRequest(x.ctx, in); err == nil {
		t.Fatal("unsupported shape approved")
	}
	in.GPUCount = 2
	_, g, err := x.st.ApproveRequest(x.ctx, in)
	x.check(err)
	if g.MaxSpec.GPUStandard != 2 || g.MaxUses != 1 {
		t.Fatal("incorrect partial approval")
	}
}
