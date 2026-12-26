package store_test

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type trainingTest struct {
	*testing.T
	ctx            context.Context
	st             *store.PG
	scope          store.TrainingScope
	owner, id, tpl uuid.UUID
	now            time.Time
	spec           model.TrainingSpec
}

func training(t *testing.T) *trainingTest {
	st := newStore(t)
	_, tpl, _ := seedPools(t, st)
	owner := uuid.New()
	x := &trainingTest{t, context.Background(), st, store.TrainingScope{Owners: map[uuid.UUID]bool{owner: true}, Claims: map[uuid.UUID][]string{owner: {"models", "unsafe", "datasets"}}}, owner, uuid.Nil, tpl, time.Now().UTC().Truncate(time.Microsecond), model.TrainingSpec{Project: "项目/vision", Script: "train.py", CPU: 1, MemoryGiB: 2, Minutes: 30}}
	_, err := st.EnsureSubject(x.ctx, owner, "r58-test", "")
	x.check(err)
	readyHome(t, st, owner)
	x.sql(`UPDATE homes SET initialized=true,backend_kind='longhorn',storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io',namespace=$2,volume_name=$3,enforce='longhorn' WHERE coder_user_id=$1`, owner, model.NamespaceFor(owner), "pvc-"+uuid.NewString())
	x.sql(`UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1`, owner)
	x.sql(`DELETE FROM gpu_types WHERE type_id=$1`, model.TrainingGPU)
	x.sql(`UPDATE gpu_types SET type_id=$1,product_name='Tesla T4',available=1,total=1 WHERE type_id='test-t4-16gb'`, model.TrainingGPU)
	return x
}

func (x *trainingTest) check(err error) {
	x.Helper()
	if err != nil {
		x.Fatal(err)
	}
}
func (x *trainingTest) sql(sql string, a ...any) {
	x.Helper()
	_, err := x.st.Pool().Exec(x.ctx, sql, a...)
	x.check(err)
}
func (x *trainingTest) submit() {
	x.Helper()
	key := uuid.New()
	j, err := x.st.SubmitTraining(x.ctx, x.owner, key, x.spec, x.now)
	x.check(err)
	again, err := x.st.SubmitTraining(x.ctx, x.owner, key, x.spec, x.now)
	x.check(err)
	if j.ID != again.ID || j.Status != "submitted" || j.Output != "LabRuns/"+j.ID.String() {
		x.Fatal(j)
	}
	x.id = j.ID
}

func (x *trainingTest) poll(status string) *model.TrainingPlan {
	x.Helper()
	plans, err := x.st.PollTraining(x.ctx, x.scope, x.now)
	x.check(err)
	if status == "" && len(plans) == 0 {
		return nil
	}
	if len(plans) != 1 || plans[0].Status != status || plans[0].ID != x.id {
		x.Fatalf("want %s got %+v", status, plans)
	}
	return &plans[0]
}

func TestTrainingHistoryPages(t *testing.T) {
	x := training(t)
	want := make(map[uuid.UUID]bool)
	for i := 0; i < 85; i++ {
		if i == 46 {
			x.now = x.now.Add(time.Second)
		}
		x.submit()
		_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
		x.check(err)
		want[x.id] = true
	}
	x.sql(`UPDATE training_jobs SET log_tail='omitted from lists' WHERE owner_id=$1`, x.owner)
	var last model.TrainingJob
	cursor := ""
	for index, n := range []int{40, 40, 5} {
		page, next, err := x.st.TrainingHistoryPage(x.ctx, x.owner, 500, cursor)
		x.check(err)
		if len(page) != n || (next == "") != (index == 2) {
			t.Fatalf("page %d length %d next %q", index, len(page), next)
		}
		for _, j := range page {
			if !want[j.ID] || j.LogTail != "" || j.Status != "cancelled" ||
				(!last.CreatedAt.IsZero() && (j.CreatedAt.After(last.CreatedAt) ||
					j.CreatedAt.Equal(last.CreatedAt) && j.ID.String() <= last.ID.String())) {
				t.Fatalf("unexpected job %s", j.ID)
			}
			last = j
			delete(want, j.ID)
		}
		cursor = next
		if index == 0 {
			other, token, err := x.st.TrainingHistoryPage(x.ctx, uuid.New(), 1, cursor)
			x.check(err)
			if len(other) != 0 || token != "" {
				t.Fatal("cursor must not change the owner")
			}
			x.now = x.now.Add(time.Second)
			x.submit()
		}
	}
	if len(want) != 0 {
		t.Fatalf("missing %d jobs", len(want))
	}
	top, next, err := x.st.TrainingHistoryPage(x.ctx, x.owner, 1, "")
	x.check(err)
	if len(top) != 1 || top[0].ID != x.id || next == "" {
		t.Fatal("latest task not returned")
	}
}

func (x *trainingTest) report(r model.TrainingReport) *model.TrainingPlan {
	x.Helper()
	p, err := x.st.ReportTraining(x.ctx, x.id, x.scope, r, x.now)
	x.check(err)
	return p
}
func (x *trainingTest) bind(phase string) model.TrainingReport {
	j, p := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Event: "bound", Phase: phase, JobUID: &j})
	r := model.TrainingReport{Event: "running", Phase: phase, JobUID: &j, PodUID: &p, LogTail: "loss=1.5"}
	x.report(r)
	return r
}
func (x *trainingTest) queue() {
	x.Helper()
	x.submit()
	x.poll("preparing")
	x.balance(500, 0, 1)
	r := x.bind("prepare")
	r.Event = "completed"
	r.ExitCode = new(int)
	r.Contract = strings.Repeat("a", 64)
	x.report(r)
	x.poll("stopping")
	current, err := x.st.TrainingByID(x.ctx, x.owner, x.id)
	x.check(err)
	history, err := x.st.TrainingHistory(x.ctx, x.owner)
	x.check(err)
	if current.Status != "preparing" || current.ExitCode != nil || current.Deadline != nil || current.LogTail != "loss=1.5" ||
		len(history) != 1 || history[0].Status != current.Status || history[0].LogTail != "" {
		x.Fatal("preparation handoff leaked internal cleanup or log", current, history)
	}
	x.balance(500, 0, 1)
	r.Event = "retired"
	p := x.report(r)
	if p.Status != "queued" || p.JobUID != nil || p.PodUID != nil {
		x.Fatal("prepare cleanup", p)
	}
	x.balance(0, 0, 1)
}
func (x *trainingTest) balance(cpu int64, gpu, available int) {
	x.Helper()
	a, err := x.st.GetAccount(x.ctx, x.owner)
	x.check(err)
	g, err := x.st.GetGPUType(x.ctx, model.TrainingGPU)
	x.check(err)
	if a.Usage.CPUMillicores != cpu || int(a.Usage.GPUStandard) != gpu || a.Usage.Workspaces != 0 || a.Reserved.GPUStandard != 0 ||
		g.Available == nil || *g.Available != available {
		x.Fatalf("ledger %v GPU %+v", a, g)
	}
}

func TestTrainingPrivateAndNoEarlyRelease(t *testing.T) {
	x := training(t)
	x.queue()
	p := x.poll("starting")
	if strings.Join(p.Claims, ",") != "datasets,models" || p.PhaseSeconds != 1800 {
		t.Fatal(p)
	}
	x.balance(1000, 1, 0)
	x.poll("starting")
	if _, err := x.st.TrainingByID(x.ctx, uuid.New(), x.id); !errors.Is(err, store.ErrNotFound) {
		t.Fatal(err)
	}
	if _, err := x.st.CancelTraining(x.ctx, uuid.New(), x.id, x.now); !errors.Is(err, store.ErrNotFound) {
		t.Fatal(err)
	}
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("duplicate pending job")
	}
	r := x.bind("train")
	_, d, err := x.st.ReserveForTest(x.ctx, store.AdmitInput{SubjectID: x.owner, WorkspaceID: uuid.New(), TemplateID: x.tpl,
		TemplateVersionID: uuid.New(), Transition: "create", Spec: x.spec.Resources("train"), BuildIntentID: uuid.New(), BuildID: uuid.New(), Now: x.now})
	x.check(err)
	if d.Allow {
		t.Fatal("double allocation")
	}
	r.Event = "retired"
	if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, r, x.now); err == nil {
		t.Fatal("early refund")
	}
	j, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if j.Status != "stopping" {
		t.Fatal(j)
	}
	x.balance(1000, 1, 0)
	bad := r
	other := uuid.New()
	bad.PodUID = &other
	if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, bad, x.now); err == nil {
		t.Fatal("wrong pod refunded")
	}
	x.balance(1000, 1, 0)
	x.report(r)
	if p := x.report(r); p.Status != "cancelled" || p.FinishedAt == nil {
		t.Fatal(p)
	}
	x.balance(0, 0, 1)
	x.poll("")
}
func TestTrainingDispatchAndExpiry(t *testing.T) {
	for _, mode := range []string{"quota", "time", "revoked", "ready", "error", "claim", "volume", "disable", "queued"} {
		t.Run(mode, func(t *testing.T) {
			x := training(t)
			x.queue()
			if mode == "queued" || mode == "quota" {
				x.sql(`UPDATE gpu_types SET available=0`)
				x.poll("")
				x.balance(0, 0, 0)
				if mode == "queued" {
					j, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
					x.check(err)
					if j.Status != "cancelled" || j.FinishedAt == nil {
						t.Fatal(j)
					}
					return
				}
				x.sql(`UPDATE gpu_types SET available=1`)
			}
			x.poll("starting")
			r := x.bind("train")
			x.poll("running")
			want := "cancelled"
			switch mode {
			case "time":
				x.now = x.now.Add(time.Hour)
				want = "timed_out"
			case "claim":
				delete(x.scope.Claims, x.owner)
			case "volume":
				x.sql(`UPDATE homes SET volume_name='pvc-changed' WHERE coder_user_id=$1`, x.owner)
			case "disable":
				delete(x.scope.Owners, x.owner)
			case "revoked":
				x.sql(`UPDATE budgets SET gpu_standard=0 WHERE coder_user_id=$1`, x.owner)
			case "error":
				r.Event = "failed"
				r.Reason = "oom"
				x.report(r)
				want = "failed"
			default:
				r.Event = "completed"
				r.ExitCode = new(int)
				x.report(r)
				want = "succeeded"
			}
			x.poll("stopping")
			x.balance(1000, 1, 0)
			r.Event = "retired"
			if p := x.report(r); p.Status != want {
				t.Fatal(p)
			}
			x.balance(0, 0, 1)
		})
	}
}

func TestTrainingInventoryAttestedPodCountedOnce(t *testing.T) {
	x := training(t)
	x.queue()
	x.poll("starting")
	r := x.bind("train")
	labels, devs := r35Good(x.now, 4)
	for _, valid := range []bool{true, false, true} {
		x.now = x.now.Add(3 * time.Second)
		var snap map[string]any
		x.check(json.Unmarshal(r35Snapshot(x.now, labels, devs), &snap))
		node := snap["nodes"].([]any)[0].(map[string]any)
		node["allocated"] = map[string]any{"gpu_cards": 1}
		uid, want := r.PodUID.String(), 3
		if !valid {
			uid = uuid.NewString()
			want = 2
		}
		node["gpu_pods"] = []any{map[string]any{"pod_uid": uid, "namespace": model.NamespaceFor(x.owner),
			"node": "lab-t4-01", "gpu_cards": 1, "training_id": x.id.String()}}
		data, err := json.Marshal(snap)
		x.check(err)
		_, err = x.st.RefreshGPUFromSnapshot(x.ctx, data, x.now)
		x.check(err)
		x.balance(1000, 1, want)
	}
	r.Event = "completed"
	r.ExitCode = new(int)
	x.report(r)
	r.Event = "retired"
	x.report(r)
	x.balance(0, 0, 4)
}

func TestTrainingInputScope(t *testing.T) {
	x := training(t)
	for _, value := range []string{"", "/home/other", "home/..", "dir/.ssh", "./folder", "a//b", "LabRuns", "LabRuns/previous", "~/test", "x\ny", "x\\a", "-opt"} {
		spec := x.spec
		spec.Project = value
		if spec.Validate() == nil {
			t.Fatalf("project accepted %q", value)
		}
	}
	spec := x.spec
	spec.Args = []string{"--password=foo"}
	if spec.Validate() == nil {
		t.Fatal("credential flags")
	}
	spec = x.spec
	spec.Args = []string{"--comment", "模型 A", "--seed", "42"}
	if spec.Validate() != nil {
		t.Fatal("valid args rejected")
	}
	x.sql(`UPDATE budgets SET gpu_standard=0 WHERE coder_user_id=$1`, x.owner)
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("no GPU grant")
	}
}

func TestTrainingGrantBoundAndRevoked(t *testing.T) {
	x := training(t)
	x.sql(`UPDATE budgets SET gpu_standard=0 WHERE coder_user_id=$1`, x.owner)
	admin := uuid.New()
	_, err := x.st.EnsureSubject(x.ctx, admin, "training-admin", "")
	x.check(err)
	req, _, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard,
		Spec: x.spec.Resources("train"), DurationSeconds: 3600, Reason: "training", Now: x.now})
	x.check(err)
	_, _, err = x.st.ApproveRequest(x.ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Reason: "ok", Now: x.now})
	x.check(err)
	x.sql(`UPDATE grants SET valid_until=$2 WHERE subject_id=$1`, x.owner, x.now.Add(time.Minute*5))
	if _, err := x.st.SubmitTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("accepted a job beyond the fixed authorization deadline")
	}
	x.spec.Minutes = 5
	x.queue()
	p := x.poll("starting")
	if p.GrantID == nil || p.PhaseSeconds != 300 {
		t.Fatalf("grant duration %+v", p)
	}
	r := x.bind("train")
	_, err = x.st.RevokeGrant(x.ctx, *p.GrantID, admin, "end", x.now.Add(20*time.Second))
	x.check(err)
	p = x.poll("stopping")
	if p.Outcome != "cancelled" {
		t.Fatal(p)
	}
	x.balance(1000, 1, 0)
	r.Event = "retired"
	x.report(r)
	x.balance(0, 0, 1)
}
