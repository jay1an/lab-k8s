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

func TestStudentServices(t *testing.T) {
	t.Run("active", func(t *testing.T) { exerciseStudentServices(t, false) })
	t.Run("portal-paused", func(t *testing.T) { exerciseStudentServices(t, true) })
}

func exerciseStudentServices(t *testing.T, paused bool) {
	t.Helper()
	st := newStore(t)
	ctx := context.Background()
	must := func(e error) {
		t.Helper()
		if e != nil {
			t.Fatal(e)
		}
	}
	actor, owner := uuid.New(), uuid.New()
	must(st.BootstrapAdmin(ctx, actor, "admin-01"))
	const teacher = "1234567812345678123456781234567812345678123456781234567812345678"
	for _, v := range []store.StudentOptions{{GPUs: 3}, {GPUs: -1}, {Advisors: []string{teacher, teacher}}, {Advisors: []string{"admin-01"}}} {
		if v.Validate() == nil {
			t.Fatal("unsafe options accepted", v)
		}
	}
	opts := store.StudentOptions{GPUs: 2, Exchange: true, Projects: true, Advisors: []string{teacher}}
	must(opts.Validate())
	m, err := st.NewRegistration(ctx, store.Registration{RequestID: uuid.New(), Username: "20262001", Role: "student", Profile: "research", Actor: actor, Access: opts})
	must(err)
	m.IDP = uuid.New()
	must(st.RecordDirectoryID(ctx, m.RequestID, m.IDP))
	must(st.ActivateRegistration(ctx, m, actor))
	p := func() store.StudentServices {
		t.Helper()
		rows, e := st.Services(ctx)
		must(e)
		if len(rows) != 1 {
			t.Fatal("no services")
		}
		return rows[0]
	}
	if v := p(); v.Owner != nil || !v.Settings.Equal(opts) || !v.Compute {
		t.Fatal(v)
	}
	must(st.LinkMember(ctx, m.Binding, owner, m.Username, true, time.Now()))
	if v := p(); v.Owner == nil || *v.Owner != owner || !v.Compute || v.Busy || !v.StorageBusy {
		t.Fatal(v)
	}
	var tier string
	var cards int
	must(st.Pool().QueryRow(ctx, `SELECT tier,gpu_standard FROM subjects JOIN budgets USING(coder_user_id) WHERE coder_user_id=$1`, owner).Scan(&tier, &cards))
	if tier != "basic" || cards != 2 { // Only the budget changes, never the retired label.
		t.Fatal(tier, cards)
	}
	if ok, err := st.StudentTraining(ctx, owner); err != nil || ok {
		t.Fatal("training before receipt")
	}
	exec := func(stmt string) {
		t.Helper()
		_, err := st.Pool().Exec(ctx, stmt, owner)
		must(err)
	}
	if st.EditServices(ctx, m.RequestID, actor, p().Revision, m.Username, "graduate", nil) == nil {
		t.Fatal("graduation during home provisioning")
	}
	exec(`UPDATE storage_tasks SET status='READY' WHERE coder_user_id=$1`)
	exec(`UPDATE homes SET status='READY', initialized=true,volume_name='pvc-example',hard_limit_bytes=requested_bytes WHERE coder_user_id=$1`)
	// CPU changes include independently decoded GPU pointers. Equal values
	// are allowed, an old quota editor may not override a service selection.
	account, err := st.GetAccount(ctx, owner)
	must(err)
	cpu := int64(3000)
	normal := int64(*account.Limits.GPUStandard)
	patch := store.SubjectPatch{ExpectedRevision: settingsVersion(t, st, owner), Limits: model.BudgetEdit{"cpu_millicores": &cpu, "gpu_standard": &normal}, Reason: "adjust CPU"}
	must(st.UpdateSubject(ctx, owner, actor, patch, time.Now()))
	patch.ExpectedRevision = settingsVersion(t, st, owner)
	patch.Limits["gpu_standard"] = nil
	if err = st.UpdateSubject(ctx, owner, actor, patch, time.Now()); err == nil {
		t.Fatal("stale CPU editor could clear GPU quota")
	}
	claim := func() *store.ServiceJob {
		t.Helper()
		j, e := st.ClaimStudent(ctx, &m.RequestID, "")
		must(e)
		if j == nil || j.UID < 200000 || j.DirectoryID != m.IDP {
			t.Fatal("unbound job", j)
		}
		return j
	}
	lock := func(j *store.ServiceJob) store.ServiceLease {
		return store.ServiceLease{ID: j.ID, Lease: j.Lease, Revision: j.Revision}
	}
	other, err := st.ClaimStudent(ctx, &m.RequestID, "other")
	must(err)
	if other != nil {
		t.Fatal("pilot claimed another account")
	}
	job := claim()
	duplicate, err := st.ClaimStudent(ctx, &job.ID, m.Username)
	must(err)
	if duplicate != nil {
		t.Fatal("leased twice")
	}
	change := func(action string, desired *store.StudentOptions) error {
		t.Helper()
		return st.EditServices(ctx, m.RequestID, actor, p().Revision, m.Username, action, desired)
	}
	if change("save", &opts) == nil {
		t.Fatal("write during a leased update")
	}
	action := func(name string, generation int64, pvc string) *store.ServiceExchange {
		t.Helper()
		v, e := st.SyncStudentExchange(ctx, store.ExchangeAction{ServiceLease: lock(job), Action: name, Generation: generation, PVC: pvc})
		must(e)
		return v
	}
	ex := action("enable", 0, "")
	if ex.Phase != "pending" || ex.PosixUID != job.UID || ex.CoderUUID != owner {
		t.Fatal(ex)
	}
	if st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "ready"}) == nil {
		t.Fatal("accepted missing receipt")
	}
	pvc := uuid.NewString()
	action("ready", 1, pvc)
	seen := store.ServiceReceipt{Exchange: true, Projects: true, Training: true, Advisors: opts.Advisors}
	report := store.ServiceReport{ServiceLease: lock(job), Stage: "ready", Observed: &seen}
	must(st.ReportServices(ctx, report))
	if ok, e := st.StudentTraining(ctx, owner); e != nil || !ok {
		t.Fatal("expected training access", e)
	}
	checkStudentProjection(t, st, owner)
	verifyProjection := func(wantMode string, wantGPU bool) {
		t.Helper()
		ds, e := st.DesiredStateSnapshot(ctx)
		must(e)
		for _, u := range ds.Users {
			if u.UserID == owner {
				if !u.ManagedStudent || u.ManagedTraining != wantGPU || u.CloudMode != wantMode {
					t.Fatalf("wrong managed projection: enrolled=%v training=%v Cloud=%q", u.ManagedStudent, u.ManagedTraining, u.CloudMode)
				}
				return
			}
		}
		t.Fatal("missing registered student")
	}
	verifyProjection("projects", true)
	visible, projects, err := st.StudentCloudAccess(ctx, owner)
	must(err)
	if !visible || !projects {
		t.Fatal("missing Cloud links")
	}
	if st.ReportServices(ctx, report) == nil {
		t.Fatal("stale worker")
	}
	if st.EditServices(ctx, m.RequestID, actor, 1, m.Username, "graduate", nil) == nil {
		t.Fatal("stale confirmation")
	}
	if st.EditServices(ctx, m.RequestID, owner, p().Revision, m.Username, "graduate", nil) == nil {
		t.Fatal("self graduation")
	}
	exec(`UPDATE ledger SET used_workspaces=1 WHERE coder_user_id=$1`)
	if v := p(); !v.Busy || v.Activity != (store.StudentActivity{Workspace: true}) {
		t.Fatalf("missing active workspace: %+v", v.Activity)
	}
	off := store.StudentOptions{Advisors: opts.Advisors}
	if change("graduate", nil) == nil || change("save", &off) == nil {
		t.Fatal("ignored running workspace")
	}
	exec(`UPDATE ledger SET used_workspaces=0,reserved_gpu_standard=1 WHERE coder_user_id=$1`)
	if v := p(); !v.Busy || v.Activity != (store.StudentActivity{GPUHeld: true}) || change("graduate", nil) == nil {
		t.Fatalf("ignored unresolved GPU charge: %+v", v.Activity)
	}
	exec(`UPDATE ledger SET reserved_gpu_standard=0 WHERE coder_user_id=$1`)
	must(change("save", &off))
	job = claim()
	revoked := action("revoke", 1, "")
	if revoked.Enabled || revoked.Retained != pvc {
		t.Fatal("lost disk anchor")
	}
	must(st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "ready", Observed: &store.ServiceReceipt{Advisors: opts.Advisors}}))
	if ok, e := st.StudentTraining(ctx, owner); e != nil || ok {
		t.Fatal("not revoked")
	}
	must(change("save", &opts))
	job = claim()
	restored := action("enable", 2, "")
	if restored.StorageID != ex.StorageID || restored.Generation != 3 || restored.Retained != pvc {
		t.Fatal("unbound restore")
	}
	if _, err = st.SyncStudentExchange(ctx, store.ExchangeAction{ServiceLease: lock(job), Action: "ready", Generation: 3, PVC: uuid.NewString()}); err == nil {
		t.Fatal("accepted another PVC")
	}
	action("ready", 3, pvc)
	must(st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "ready", Observed: &seen}))
	must(change("graduate", nil))
	job = claim()
	exec(`UPDATE ledger SET reserved_workspaces=1 WHERE coder_user_id=$1`)
	if st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "retiring", Idle: true, PapersClear: true}) == nil {
		t.Fatal("did not recheck")
	}
	must(st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "blocked", Issue: "running"}))
	exec(`UPDATE ledger SET reserved_workspaces=0 WHERE coder_user_id=$1`)
	if p().Retirement != "" {
		t.Fatal("would graduate without confirmation")
	}
	if paused {
		// Graduation must not require giving back portal access first.
		status := model.AccountSuspended
		err = st.UpdateSubject(ctx, owner, actor, store.SubjectPatch{ExpectedRevision: settingsVersion(t, st, owner), Status: &status, Reason: "pause portal"}, time.Now())
		must(err)
	}
	must(change("graduate", nil))
	job = claim()
	if job.Active == paused {
		t.Fatal("unexpected activation before graduation")
	}
	if err := st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "retiring", Idle: true}); err == nil {
		t.Fatal("graduated without a paper inventory")
	}
	must(st.ReportServices(ctx, store.ServiceReport{ServiceLease: lock(job), Stage: "retiring", Idle: true, PapersClear: true}))
	job = claim()
	if change("save", &opts) == nil {
		t.Fatal("retired edit")
	}
	final := store.ServiceReport{ServiceLease: lock(job), Stage: "graduated", Idle: true, PapersClear: true, IdentityClosed: true, MountsClosed: true, DataRetained: true}
	if !errors.Is(st.ReportServices(ctx, final), store.ErrConflict) {
		t.Fatal("incomplete revocation accepted")
	}
	if action("revoke", 3, "").Retained != pvc {
		t.Fatal("missing retained volume")
	}
	must(st.ReportServices(ctx, final))
	verifyProjection("none", false)
	visible, projects, err = st.StudentCloudAccess(ctx, owner)
	must(err)
	if visible || projects {
		t.Fatal("retired links still active")
	}
	if p().Completed == nil || p().Stage != "graduated" {
		t.Fatal("incomplete graduation")
	}
	if err := st.UpdateSubject(ctx, owner, actor, store.SubjectPatch{ExpectedRevision: settingsVersion(t, st, owner), Limits: model.BudgetEdit{"cpu_millicores": &cpu}, Reason: "try"}, time.Now()); err == nil {
		t.Fatal("retired account mutable")
	}
	if ok, e := st.MemberEligible(ctx, m); e != nil || ok {
		t.Fatal("retired password reset")
	}
	home, err := st.GetHome(ctx, owner)
	must(err)
	if home.VolumeName != "pvc-example" {
		t.Fatal("lost personal volume")
	}
}
