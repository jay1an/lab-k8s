package store_test

import (
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestProjectViewsUseOnlyExistingHome(t *testing.T) {
	x, admin := managedTraining(t, "")
	change := func(options store.StudentOptions) *store.ServiceJob {
		t.Helper()
		rows, err := x.st.Services(x.ctx)
		x.check(err)
		item := rows[0]
		x.check(x.st.EditServices(x.ctx, item.ID, admin, item.Revision, item.Username, "save", &options))
		job, err := x.st.ClaimStudent(x.ctx, &item.ID, "")
		x.check(err)
		if job == nil {
			t.Fatal("missing leased job")
		}
		return job
	}
	lease := func(j *store.ServiceJob) store.ServiceLease {
		return store.ServiceLease{ID: j.ID, Lease: j.Lease, Revision: j.Revision}
	}
	links := func(want bool) {
		t.Helper()
		disk, visible, err := x.st.StudentCloudAccess(x.ctx, x.owner)
		x.check(err)
		if disk || visible != want {
			t.Fatalf("exchange=%v projects=%v expected projects=%v", disk, visible, want)
		}
		rec, err := x.st.GetExchangeRecord(x.ctx, x.owner)
		x.check(err)
		if rec != nil {
			t.Fatal("project access allocated an exchange")
		}
	}
	view := func(j *store.ServiceJob, action, id string) (*store.ProjectView, error) {
		return x.st.SyncStudentProjects(x.ctx, store.ProjectAction{ServiceLease: lease(j), Action: action, ViewID: id})
	}
	projects := store.StudentOptions{Projects: true}
	job := change(projects)
	if _, err := view(job, "open", ""); err == nil {
		t.Fatal("unready namespace")
	}
	x.check(x.st.UpsertNamespaceStatus(x.ctx, model.NamespaceStatusRow{CoderUserID: x.owner, Namespace: model.NamespaceFor(x.owner), Ready: true}, x.now))
	done := store.ServiceReport{ServiceLease: lease(job), Stage: "ready", Observed: &store.ServiceReceipt{Projects: true}}
	if x.st.ReportServices(x.ctx, done) == nil {
		t.Fatal("missing binding accepted")
	}
	first, err := view(job, "open", "")
	x.check(err)
	if first.UID != job.UID || first.Volume != job.Volume || len(first.ID) != 32 {
		t.Fatal("wrong home")
	}
	again, err := view(job, "open", "")
	x.check(err)
	if *first != *again {
		t.Fatal("duplicate opening replaced binding")
	}
	links(false)
	state, err := x.st.DesiredStateSnapshot(x.ctx)
	x.check(err)
	found := false
	for _, user := range state.Users {
		if user.UserID == x.owner && user.ProjectViewID == first.ID && user.Exchange == nil {
			found = true
		}
	}
	if !found {
		t.Fatal("missing private Home projection")
	}
	x.check(x.st.ReportServices(x.ctx, done))
	links(true)
	if _, err := view(job, "close", first.ID); err == nil {
		t.Fatal("stale lease")
	}
	job = change(store.StudentOptions{})
	links(false)
	if job.ProjectView == nil || *job.ProjectView != *first {
		t.Fatal("lost binding before cleanup")
	}
	if _, err := view(job, "close", uuid.NewString()); err == nil {
		t.Fatal("wrong identity")
	}
	gone := store.ServiceReport{ServiceLease: lease(job), Stage: "ready", Observed: &store.ServiceReceipt{}}
	if x.st.ReportServices(x.ctx, gone) == nil {
		t.Fatal("reported removal before cleanup")
	}
	_, err = view(job, "close", first.ID)
	x.check(err)
	x.check(x.st.ReportServices(x.ctx, gone))
	links(false)
	job = change(projects)
	second, err := view(job, "open", "")
	x.check(err)
	if first.ID == second.ID || first.Volume != second.Volume {
		t.Fatal("re-enrollment must rotate access and keep data")
	}
	x.check(x.st.ReportServices(x.ctx, store.ServiceReport{ServiceLease: lease(job), Stage: "ready", Observed: &store.ServiceReceipt{Projects: true}}))
	job = change(store.StudentOptions{Projects: true, Exchange: true})
	enable := store.ExchangeAction{ServiceLease: lease(job), Action: "enable"}
	if _, err := x.st.SyncStudentExchange(x.ctx, enable); err == nil {
		t.Fatal("cannot overlap two DAV grants")
	}
	_, err = view(job, "close", second.ID)
	x.check(err)
	_, err = x.st.SyncStudentExchange(x.ctx, enable)
	x.check(err)
}
