package store_test

import (
	"context"
	"strconv"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/resources"
	"lab.internal/lab-policy/internal/store"
)

func (x *trainingTest) statement(period string) store.CreditStatement {
	x.Helper()
	v, err := x.st.GPUCredits(x.ctx, x.owner, period, "", x.now)
	x.check(err)
	return v
}

func TestCreditTrainingLifecycle(t *testing.T) {
	for _, event := range []string{"completed", "script_error", "pod_lost", "cancel", "deadline", "no_proof", "fast", "fault"} {
		t.Run(event, func(t *testing.T) {
			x := training(t)
			// Begin on the last minute of the month. No balance is available.
			x.now = time.Date(2026, 12, 31, 15, 59, 0, 0, time.UTC)
			admin := uuid.New()
			x.check(x.st.BootstrapAdmin(x.ctx, admin, "manager"))
			x.check(x.st.UpdateSubject(x.ctx, x.owner, admin, store.SubjectPatch{ExpectedRevision: settingsVersion(t, x.st, x.owner), MonthlyCredits: new(int), Reason: "zero for simulation"}, x.now))
			x.queue()
			if v := x.statement(""); v.Count != 0 || v.Balance != 0 {
				t.Fatal("billed CPU preparation", v)
			}
			x.now = x.now.Add(15 * time.Second)
			x.sql("UPDATE gpu_types SET observed_at=$1", x.now)
			if event == "fault" {
				x.sql(`ALTER TABLE gpu_credit_runs RENAME TO unavailable_simulation`)
			}
			x.poll("starting")
			if event != "fault" {
				if v := x.statement(""); v.Held != 1800 || v.Balance != -1800 || v.Items[0].QueueSeconds != 15 || v.Items[0].PointsPerHour != 1 {
					t.Fatal("wrong dispatch", v)
				}
			}
			job, pod := uuid.New(), uuid.New()
			x.report(model.TrainingReport{Phase: "train", Event: "bound", JobUID: &job})
			start := x.now.Add(12 * time.Second)
			r := model.TrainingReport{Phase: "train", Event: "running", JobUID: &job, PodUID: &pod}
			if event != "no_proof" {
				r.GPUInterval = &model.GPUInterval{StartedAt: start}
			}
			x.now = start.Add(2 * time.Second)
			if event != "fast" {
				x.report(r)
				x.report(r)
			}
			end := start.Add(75 * time.Second)
			x.now = end.Add(7 * time.Second)
			want := int64(75)
			switch event {
			case "cancel":
				_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, end)
				x.check(err)
			case "deadline":
				x.now = start.Add(1801 * time.Second)
				x.poll("stopping")
				// Stale evidence cannot bridge an outage to the deadline.
				want = 2
			case "pod_lost", "script_error":
				r.Event, r.Reason = "failed", event
				if event == "script_error" {
					r.GPUInterval.FinishedAt = &end
				} else {
					want = 0
					r.GPUInterval = nil
				}
				x.report(r)
			default:
				r.Event = "completed"
				r.ExitCode = new(int)
				if r.GPUInterval != nil {
					r.GPUInterval.FinishedAt = &end
				} else {
					want = 0
				}
				x.report(r)
				x.report(r)
			}
			// A closed simulation must never return a physical GPU early.
			x.balance(1000, 1, 0)
			x.now = x.now.Add(2 * time.Minute)
			r.Event = "retired"
			x.report(r)
			x.report(r)
			x.balance(0, 0, 1)
			if event == "fault" {
				return
			}
			if v := x.statement(""); v.Count != 0 || v.Held != 0 || v.Used != 0 {
				t.Fatal("rolled into next month", v)
			}
			v := x.statement("2026-12")
			if v.Used != want || v.Held != 0 || v.Count != 1 || v.Returned != 1800-want || v.Balance != -want || v.Items[0].ID != x.id {
				t.Fatal("incorrect statement", v)
			}
			if (v.Review != 0) != (event == "deadline" || event == "no_proof" || event == "pod_lost") {
				t.Fatal("review", v)
			}
		})
	}
}

func TestCreditLockedLedgerDoesNotBlockTraining(t *testing.T) {
	for _, stage := range []string{"start", "end"} {
		t.Run(stage, func(t *testing.T) {
			x := training(t)
			x.queue()
			x.now = x.now.Add(time.Second)
			period := credits.Month(x.now)
			if stage == "end" {
				x.poll("starting")
			}
			holder, err := x.st.Pool().Begin(x.ctx)
			x.check(err)
			defer holder.Rollback(context.Background())
			_, err = holder.Exec(x.ctx, "LOCK TABLE gpu_credit_runs IN ACCESS EXCLUSIVE MODE")
			x.check(err)
			// Even a long DDL lock cannot extend this admission or stop
			// beyond the short test deadline.
			ctx, cancel := context.WithTimeout(x.ctx, 3*time.Second)
			defer cancel()
			x.ctx = ctx
			if stage == "start" {
				x.poll("starting")
				x.check(holder.Rollback(ctx))
				if x.statement(period).Count != 0 {
					t.Fatal("invented a missed dispatch")
				}
				return
			}
			r := x.bind("train")
			r.Event = "completed"
			r.ExitCode = new(int)
			x.report(r)
			r.Event = "retired"
			x.report(r)
			x.balance(0, 0, 1)
			x.check(holder.Rollback(ctx))
			for _, want := range []int64{1, 0} {
				n, err := x.st.ReconcileCreditRuns(x.ctx)
				x.check(err)
				if n != want {
					t.Fatal("unexpected repaired holds", n)
				}
				v := x.statement(period)
				if v.Held != 0 || v.Used != 0 || v.Review != 1 || v.Count != 1 || v.Items[0].State != "waived" || v.Items[0].Outcome != "unconfirmed" {
					t.Fatal("missed receipt charged or still held", v)
				}
			}
		})
	}
}

func TestCreditTwoCardsNoBalanceGate(t *testing.T) {
	x := training(t)
	x.hardware(2)
	x.sql(`UPDATE budgets SET gpu_monthly_credits=0,gpu_standard=2 WHERE coder_user_id=$1`, x.owner)
	x.queue()
	x.observe([]int{0, 0}, nil)
	p := x.poll("starting")
	job, pod := uuid.New(), uuid.New()
	x.report(model.TrainingReport{Event: "bound", Phase: "train", JobUID: &job})
	start := x.now.Add(time.Second)
	end := start.Add(13 * time.Second)
	x.now = end.Add(time.Second)
	r := model.TrainingReport{Phase: "train", Event: "completed", JobUID: &job, PodUID: &pod, Node: "wrong-node", ExitCode: new(int),
		GPUInterval: &model.GPUInterval{StartedAt: start, FinishedAt: &end}}
	if _, err := x.st.ReportTraining(x.ctx, x.id, x.scope, r, x.now); err == nil {
		t.Fatal("accepted wrong node")
	}
	if v := x.statement(credits.Month(start.Add(-time.Second))); v.Used != 0 {
		t.Fatal("unattested report recorded")
	}
	r.Node = p.Placement.Node
	x.report(r)
	if v := x.statement(credits.Month(start.Add(-time.Second))); v.Used != 26 || v.Balance != -26 || v.Review != 0 {
		t.Fatal(v)
	}
}

func TestCreditWorkspaceLifetimes(t *testing.T) {
	x := training(t)
	x.now = x.now.Add(-3 * time.Minute)
	period := credits.Month(x.now)
	x.sql("UPDATE gpu_types SET observed_at=$1", x.now)
	req := store.AdmitInput{SubjectID: x.owner, WorkspaceID: uuid.New(), TemplateID: x.tpl, TemplateVersionID: uuid.New(),
		Transition: "create", Spec: x.spec.Resources("train"), BuildIntentID: uuid.New(), BuildID: uuid.New(), Now: x.now}
	r, d, err := x.st.ReserveForTest(x.ctx, req)
	x.check(err)
	if !d.Allow {
		t.Fatal(d.Err)
	}
	_, err = x.st.RegisterBindingRevision(x.ctx, model.WorkspaceBinding{WorkspaceID: req.WorkspaceID, CoderUserID: req.SubjectID, TemplateID: req.TemplateID,
		TemplateVersionID: req.TemplateVersionID, Namespace: model.NamespaceFor(x.owner), Pool: r.Pool, Spec: req.Spec, ReservationID: r.ID,
		BuildID: r.BuildID, SpecRevision: r.SpecRevision, RegisteredAt: x.now})
	x.check(err)
	uid := uuid.NewString()
	first := x.now.Add(15 * time.Second)
	o := store.Observation{WorkspaceID: r.WorkspaceID, CoderUserID: x.owner, Namespace: model.NamespaceFor(x.owner), BuildID: *r.BuildID,
		ReservationID: r.ID, SpecRevision: r.SpecRevision, Kind: "pod", Name: "ws", State: "running", ObjectUID: uid,
		ObservedAt: first.Add(time.Minute), Source: "kubernetes", ListComplete: true, ScanID: uuid.New(), GPUStandard: 1,
		GPUInterval: &model.GPUInterval{StartedAt: first}}
	report := func(want int) {
		t.Helper()
		n, _, err := x.st.RecordObservations(x.ctx, []store.Observation{o})
		x.check(err)
		if n != want {
			t.Fatalf("accepted %d, want %d", n, want)
		}
	}
	report(1)
	report(1)
	o.ObservedAt = first
	report(0)
	x.now = first.Add(86 * time.Second)
	if v := x.statement(period); v.Count != 1 || v.Used != 60 || v.Items[0].State != "running" {
		t.Fatal("bad live evidence", v)
	}
	active, err := x.st.GPUActivity(x.ctx, x.now)
	x.check(err)
	pod := resources.GPUPod{Node: "compute", Namespace: o.Namespace, PodUID: uid, WorkspaceID: r.WorkspaceID.String(),
		BuildID: r.BuildID.String(), ReservationID: r.ID.String(), SpecRevision: strconv.FormatInt(r.SpecRevision, 10), GPUCards: 1}
	if user := active.Occupant(pod); user == nil || user.Source != "workspace" || user.Username != "r58-test" {
		t.Fatal("unmatched live workspace")
	}
	changed := pod
	changed.BuildID = uuid.NewString()
	if active.Occupant(changed) != nil {
		t.Fatal("attributed previous build")
	}
	expired, err := x.st.GPUActivity(x.ctx, x.now.Add(2*time.Minute))
	x.check(err)
	if expired.Occupant(pod) != nil {
		t.Fatal("accepted stale observation")
	}
	o.State, o.GPUInterval, o.ScanID, o.ObservedAt = "missing", nil, uuid.New(), x.now
	report(1)
	gone, err := x.st.GPUActivity(x.ctx, x.now)
	x.check(err)
	if gone.Occupant(pod) != nil {
		t.Fatal("attributed missing pod")
	}
	release := releaseReq(r, uid, o.ScanID)
	release.ObservedAt = x.now
	for range 2 {
		ok, _, err := x.st.ReleaseInstance(x.ctx, release, x.now)
		x.check(err)
		if !ok {
			t.Fatal("release ignored")
		}
	}
	if v := x.statement(period); v.Count != 1 || v.Used != 60 || v.Review != 1 {
		t.Fatal("missing stop evidence charged", v)
	}
	stops, err := x.st.PendingCreditStops(x.ctx)
	x.check(err)
	if len(stops) != 1 || stops[0].Build != req.BuildID {
		t.Fatal(stops)
	}
	stop := first.Add(67 * time.Second)
	x.check(x.st.RecordCreditStop(x.ctx, stops[0], &stop))
	x.check(x.st.RecordCreditStop(x.ctx, stops[0], &x.now))
	if v := x.statement(period); v.Used != 67 || v.Review != 0 || v.Held != 0 {
		t.Fatal("charged cleanup time", v)
	}
}
