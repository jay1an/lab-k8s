package store_test

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// Use the real member registration, enrollment and operator receipt. No direct
// update of a student's tier, service selection, training role or GPU budget.
func managedTraining(t *testing.T, mode string) (*trainingTest, uuid.UUID) {
	t.Helper()
	x := training(t)
	admin := uuid.New()
	x.check(x.st.BootstrapAdmin(x.ctx, admin, "manager"))
	x.owner = uuid.New()
	x.scope = store.TrainingScope{ManagedStudents: true}
	m, err := x.st.NewRegistration(x.ctx, store.Registration{RequestID: uuid.New(), Username: "student-81", Role: "student", Profile: "starter",
		Actor: admin, Access: store.StudentOptions{Training: mode}})
	x.check(err)
	m.IDP = uuid.New()
	x.check(x.st.RecordDirectoryID(x.ctx, m.RequestID, m.IDP))
	x.check(x.st.ActivateRegistration(x.ctx, m, admin))
	x.check(x.st.LinkMember(x.ctx, m.Binding, x.owner, m.Username, true, x.now))
	x.sql(`UPDATE storage_tasks SET status='READY' WHERE coder_user_id=$1`, x.owner)
	x.sql(`UPDATE homes SET status='READY', initialized=true,volume_name=$2,hard_limit_bytes=requested_bytes,
        backend_kind='longhorn',storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io',namespace=$3,enforce='longhorn'
        WHERE coder_user_id=$1`, x.owner, "pvc-"+uuid.NewString(), model.NamespaceFor(x.owner))
	if ok, err := x.st.StudentTraining(x.ctx, x.owner); err != nil || ok {
		t.Fatal("training before worker receipt", err)
	}
	if mode != "" {
		task, err := x.st.ClaimStudent(x.ctx, &m.RequestID, "")
		x.check(err)
		if task == nil {
			t.Fatal("expected a receipt request")
		}
		x.check(x.st.ReportServices(x.ctx, store.ServiceReport{
			ServiceLease: store.ServiceLease{ID: task.ID, Revision: task.Revision, Lease: task.Lease}, Stage: "ready",
			Observed: &store.ServiceReceipt{Training: true}}))
	}
	return x, admin
}

func (x *trainingTest) jobGrant(actor uuid.UUID, seconds int) *model.Grant {
	x.Helper()
	req, _, err := x.st.CreateRequest(x.ctx, store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard,
		GPUScope: model.TrainingGrant, Spec: model.Spec{GPUStandard: x.spec.Cards()}, DurationSeconds: int64(seconds), Reason: "train", Now: x.now})
	x.check(err)
	approval := store.ApproveInput{RequestID: req.ID, ActorID: actor, GPUCount: x.spec.Cards(), RunSeconds: seconds,
		ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Reason: "reviewed", Now: x.now}
	wrong := approval
	wrong.RunSeconds++
	if _, _, err := x.st.ApproveRequest(x.ctx, wrong); err == nil {
		x.Fatal("oversized duration")
	}
	wrong = approval
	wrong.GPULimitChange = &store.GPULimitChange{Pool: model.PoolGPUStandard, Desired: 2}
	if _, _, err := x.st.ApproveRequest(x.ctx, wrong); err == nil {
		x.Fatal("training changed workspace quota")
	}
	_, g, err := x.st.ApproveRequest(x.ctx, approval)
	x.check(err)
	if ok, _ := g.Covers(x.owner, model.PoolGPUStandard, x.spec.Resources("train"), nil, x.now); ok {
		x.Fatal("approval leaked to workspace")
	}
	return g
}

func TestJobOnlyTraining(t *testing.T) {
	x, _ := managedTraining(t, "single")
	details, err := x.st.AccountDetails(x.ctx, x.owner)
	x.check(err)
	cap := details.TrainingAllowance
	if cap == nil || cap.StandardCards != 1 || cap.MaxMinutes != 480 {
		t.Fatal(cap)
	}
	for _, minutes := range []int{481, 1440} {
		spec := x.spec
		spec.Minutes = minutes
		if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), spec, x.now); err == nil {
			t.Fatal("oversized request")
		}
	}
	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err != nil {
		t.Fatal(err)
	}
	state, err := x.st.DesiredStateSnapshot(x.ctx)
	x.check(err)
	for _, u := range state.Users {
		if u.UserID == x.owner {
			if !u.ManagedTraining || u.Quota.GPUTotal != 1 {
				t.Fatal("namespace cannot run single-card jobs")
			}
			acct, err := x.st.GetAccount(x.ctx, x.owner)
			x.check(err)
			if *acct.Limits.GPUStandard != 0 || acct.CheckReserve(x.spec.Resources("train"), true) == nil {
				t.Fatal("workspace budget was raised")
			}
			return
		}
	}
	t.Fatal("student missing")
}

func TestBusyCoveredTrainingPreservesApproval(t *testing.T) {
	x, admin := managedTraining(t, "single")
	x.hardware(2)
	grant := x.jobGrant(admin, 1800)
	// Even an explicitly selected grant should remain untouched if
	// the student was given normal access before dispatch.
	x.spec.ApprovalID = &grant.ID
	x.hardware(1)
	x.spec.Launcher = "python"
	x.queue()
	x.observe([]int{1, 0}, nil)
	x.sql(`UPDATE ledger SET used_gpu_standard=1 WHERE coder_user_id=$1`, x.owner)
	x.poll("")
	j, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if j.Reason != "waiting_for_quota" {
		t.Fatalf("expected to wait for normal capacity, got %s", j.Reason)
	}
	x.sql(`UPDATE ledger SET used_gpu_standard=0 WHERE coder_user_id=$1`, x.owner)
	if x.poll("starting").GrantID != nil {
		t.Fatal("used a grant for a job within the allowance")
	}
	grants, err := x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	if len(grants) != 1 || grants[0].ID != grant.ID || grants[0].UsesConsumed != 0 || grants[0].DispatchedAt != nil {
		t.Fatal("spent paired-card approval on a single-card job")
	}
}

func TestManagedApprovalWaitsForPairedCards(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	checkActivity := func(status string, charged bool) {
		t.Helper()
		rows, err := x.st.Services(x.ctx)
		x.check(err)
		want := store.StudentActivity{Training: status, GPUHeld: charged}
		if len(rows) != 1 || rows[0].Activity != want || rows[0].Busy != (status != "") {
			t.Fatalf("expected activity %+v, received %+v", want, rows)
		}
	}
	checkActivity("", false)
	x.hardware(2)
	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("no approval")
	}
	grant := x.jobGrant(admin, 1800)
	wrong := uuid.New()
	for _, id := range []*uuid.UUID{nil, &uuid.Nil, &wrong} {
		x.spec.ApprovalID = id
		if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
			t.Fatal("used an unselected approval")
		}
	}
	x.spec.ApprovalID = &grant.ID
	x.queue()
	x.observe([]int{1, 1}, nil)
	x.poll("")
	waiting, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	checkActivity("queued", false)
	status := model.AccountSuspended
	if err = x.st.UpdateSubject(x.ctx, x.owner, admin, store.SubjectPatch{ExpectedRevision: settingsVersion(t, x.st, x.owner), Status: &status, Reason: "busy"}, x.now); err == nil {
		t.Fatal("suspended a student with queued training")
	}
	if waiting.Reason != "waiting_for_node" {
		t.Fatal(waiting.Reason)
	}
	grants, err := x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	if len(grants) != 1 || grants[0].DispatchedAt != nil || grants[0].UsesConsumed != 0 {
		t.Fatal("waiting consumed grant")
	}
	x.now = x.now.Add(45 * time.Minute)
	x.observe([]int{0, 1}, nil)
	p := x.poll("starting")
	if p.GrantID == nil || *p.GrantID != grant.ID || p.PhaseSeconds != 1800 ||
		p.Deadline == nil || !p.Deadline.Equal(x.now.Add(30*time.Minute)) {
		t.Fatal("queue reduced run budget", p)
	}
	checkActivity("starting", true)
	x.now = x.now.Add(17 * time.Minute)
	x.poll("starting")
	grants, err = x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	if grants[0].UsesConsumed != 1 || grants[0].DispatchedAt == nil {
		t.Fatal("approval was not consumed exactly once")
	}
	live, _, err := x.st.ListGrants(x.ctx, store.GrantFilter{SubjectID: &x.owner, At: x.now, States: []model.GrantState{model.GrantInUse}})
	x.check(err)
	if len(live) != 1 || live[0].StateAt(x.now) != model.GrantInUse || live[0].RunDeadline == nil ||
		live[0].ActiveTrainingID == nil || *live[0].ActiveTrainingID != x.id ||
		!live[0].RunDeadline.Equal(*p.Deadline) {
		t.Fatal("running approval lost at end of dispatch window", live)
	}
	acct, err := x.st.GetAccount(x.ctx, x.owner)
	x.check(err)
	if *acct.Limits.GPUStandard != 0 || acct.Usage.GPUStandard != 2 {
		t.Fatal("wrong combined usage")
	}
	if err := acct.CheckReserve(model.Spec{CPUMillicores: 500, MemoryBytes: 1 << 30}, true); err != nil {
		t.Fatal("CPU development blocked by training", err)
	}
	x.confirmTrainingRevocation(grant.ID, admin, x.now)
	p = x.poll("stopping")
	if p.Outcome != "cancelled" {
		t.Fatal("revocation ignored")
	}
	x.balance(1000, 2, 1)
	x.report(model.TrainingReport{Phase: "train", Event: "retired"})
	x.balance(0, 0, 3)
	checkActivity("", false)
	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("second use")
	}
}

func TestManagedTrainingApprovalExpiresBeforeDispatch(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	g := x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &g.ID
	x.queue()
	x.now = g.ValidUntil
	x.poll("")
	row, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if row.Status != "cancelled" {
		t.Fatal(row.Status)
	}
	x.balance(0, 0, 1)
}

func TestManagedTrainingApprovalCannotBeSubstituted(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	g := x.jobGrant(admin, 1800)
	x.spec.ApprovalID = &g.ID
	x.queue()
	_, err := x.st.RevokeGrant(x.ctx, store.RevokeInput{GrantID: g.ID, ActorID: admin, Reason: "change", Now: x.now})
	x.check(err)
	x.jobGrant(admin, 3600)
	x.poll("")
	row, err := x.st.TrainingByID(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	if row.Status != "cancelled" || row.Reason != "access_changed" {
		t.Fatalf("job survived withdrawal: %s %s", row.Status, row.Reason)
	}
	grants, err := x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	for _, grant := range grants {
		if grant.UsesConsumed != 0 {
			t.Fatal("another approval was consumed")
		}
	}
}

func TestUnchangedStudentHasNoNewAccess(t *testing.T) {
	x, _ := managedTraining(t, "")
	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err != store.ErrNotFound {
		t.Fatal(err)
	}
	for _, o := range []store.StudentOptions{{GPUs: 1, Training: "single"}, {Training: "unknown"}} {
		if o.Validate() == nil {
			t.Fatal("ambiguous training entitlement")
		}
	}
}

func TestApprovalOnlyTrainingWithdrawal(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	issued := x.jobGrant(admin, 1200)
	input := store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard, GPUScope: model.TrainingGrant,
		Spec: model.Spec{GPUStandard: 1}, DurationSeconds: 900, Reason: "second", Now: x.now}
	pending, _, err := x.st.CreateRequest(x.ctx, input)
	x.check(err)
	edit := func(mode string) {
		items, err := x.st.Services(x.ctx)
		x.check(err)
		if len(items) != 1 {
			t.Fatal("expected one student")
		}
		item := items[0]
		x.check(x.st.EditServices(x.ctx, item.ID, admin, item.Revision, item.Username, "save", &store.StudentOptions{Training: mode}))
	}
	edit("")
	if _, _, err := x.st.CreateRequest(x.ctx, input); err == nil {
		t.Fatal("training request during withdrawal")
	}
	edit("approval")
	grants, err := x.st.GrantsForSubject(x.ctx, x.owner)
	x.check(err)
	row, err := x.st.GetRequest(x.ctx, pending.ID)
	x.check(err)
	if len(grants) != 1 || grants[0].ID != issued.ID || grants[0].RevokedAt == nil || row.Status != "CANCELLED" {
		t.Fatal("old training approvals survived withdrawal")
	}
}

func TestConcurrentTrainingDecisionsAgreeWithIssuedGrant(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	ctx, cancel := context.WithTimeout(x.ctx, 10*time.Second)
	defer cancel()
	for i := 0; i < 6; i++ {
		req, _, err := x.st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: x.owner, Pool: model.PoolGPUStandard,
			GPUScope: model.TrainingGrant, Spec: model.Spec{GPUStandard: 1}, DurationSeconds: 900, Reason: "concurrent", Now: x.now})
		x.check(err)
		ready := make(chan struct{})
		results := make(chan error, 4)
		for j := 0; j < 2; j++ {
			go func() {
				<-ready
				_, _, err := x.st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, GPUCount: 1,
					RunSeconds: 900, ValidFrom: x.now, ValidUntil: x.now.Add(time.Hour), Reason: "reviewed", Now: x.now})
				results <- err
			}()
		}
		go func() { <-ready; _, err := x.st.CancelRequest(ctx, req.ID, x.owner, "withdraw", x.now); results <- err }()
		go func() { <-ready; _, err := x.st.RejectRequest(ctx, req.ID, admin, "reject", x.now); results <- err }()
		close(ready)
		accepted := 0
		for j := 0; j < 4; j++ {
			err := <-results
			var problem *model.Error
			if err == nil {
				accepted++
			} else if !errors.As(err, &problem) || problem.Code != model.CodeConflict {
				t.Fatalf("unexpected decision failure: %v", err)
			}
		}
		row, err := x.st.GetRequest(ctx, req.ID)
		x.check(err)
		var count int
		x.check(x.st.Pool().QueryRow(ctx, `SELECT count(*) FROM grants WHERE request_id=$1`, req.ID).Scan(&count))
		if accepted != 1 || (row.Status == "APPROVED") != (count == 1) || (row.GrantID != nil) != (count == 1) || count > 1 {
			t.Fatalf("decision winners=%d, final=%s, grants=%d", accepted, row.Status, count)
		}
	}
}
