package store_test

import (
	"errors"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestResourceTemplateAssignment(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	owner, admin := uuid.New(), uuid.New()
	must(st.BootstrapAdmin(ctx, admin, "manager"))
	create := func(name string, cores, disk, gpus, credits int, mode string) store.TemplateRef {
		t.Helper()
		spec := store.TemplateSpec{Name: name, Cores: cores, MemoryGiB: 14, Workspaces: 2, HomeGiB: disk, GPUs: gpus, Training: mode, MonthlyCredits: credits}
		row, err := st.ChangeResourceTemplate(ctx, admin, store.TemplateRef{ID: uuid.New()}, &spec)
		must(err)
		return row.TemplateRef
	}
	first := create("训练", 4, 55, 1, 12, "")
	second := create("教学", 2, 22, 0, 0, "approval")
	opts := store.StudentOptions{GPUs: 1, Exchange: true, Projects: true}
	m, err := st.NewRegistration(ctx, store.Registration{RequestID: uuid.New(), Username: "learner", Role: "student", Profile: "custom", Template: &first, Actor: admin, Access: opts})
	must(err)
	other := m
	other.Template = &second
	if m.SameRequest(other) {
		t.Fatal("replay swapped selected template")
	}
	m.IDP = uuid.New()
	must(st.RecordDirectoryID(ctx, m.RequestID, m.IDP))
	must(st.ActivateRegistration(ctx, m, admin))
	must(st.LinkMember(ctx, m.Binding, owner, m.Username, true, time.Now()))
	exec := func(stmt string) { t.Helper(); _, err := st.Pool().Exec(ctx, stmt, owner); must(err) }
	exec(`UPDATE storage_tasks SET status='READY' WHERE coder_user_id=$1`)
	exec(`UPDATE homes SET status='READY', initialized=true,volume_name='pvc-example',hard_limit_bytes=requested_bytes WHERE coder_user_id=$1`)
	get := func() store.AccountDetails {
		t.Helper()
		d, err := st.AccountDetails(ctx, owner)
		must(err)
		return d
	}
	setup, err := st.StudentSetup(ctx, owner)
	must(err)
	if setup.Template == nil || *setup.Template != first {
		t.Fatal("missing onboarding selection")
	}
	before := get()
	if *before.Account.Limits.GPUStandard != 1 || before.MonthlyCredits != 12 || *before.Account.Limits.HomeBytes != 55*engine.GiB {
		t.Fatal("initial selection")
	}
	update := func(ref store.TemplateRef, rev int64, reason string) {
		t.Helper()
		selection := &store.TemplateAssignment{TemplateRef: ref, ApplyGPU: rev != 0, ServiceRevision: rev}
		err := st.UpdateSubject(ctx, owner, admin, store.SubjectPatch{ExpectedRevision: settingsVersion(t, st, owner), Template: selection, Reason: "test"}, time.Now())
		if reason == "" {
			must(err)
			return
		}
		var problem *model.Error
		if !errors.As(err, &problem) || problem.Details["reason"] != reason {
			t.Fatalf("want %s, got %v", reason, err)
		}
	}
	update(second, before.ServiceRevision+1, "student_changed")
	exec(`UPDATE ledger SET reserved_cpu=3000 WHERE coder_user_id=$1`)
	update(second, before.ServiceRevision, "student_busy")
	exec(`UPDATE ledger SET reserved_cpu=0 WHERE coder_user_id=$1`)
	if get().MonthlyCredits != 12 {
		t.Fatal("partial change on conflict")
	}
	update(second, 0, "")
	d := get()
	if *d.Account.Limits.GPUStandard != 1 || d.ServiceRevision != before.ServiceRevision || d.MonthlyCredits != 0 ||
		*d.Account.Limits.CPUMillicores != 2000 || *d.Account.Limits.HomeBytes != 55*engine.GiB {
		t.Fatal("copy changed GPU access, shrank personal disk or ignored credits")
	}
	update(second, d.ServiceRevision, "")
	plans, err := st.Services(ctx)
	must(err)
	if len(plans) != 1 || !plans[0].Settings.Exchange || !plans[0].Settings.Projects || plans[0].Settings.Training != "approval" ||
		*get().Account.Limits.GPUStandard != 0 || plans[0].Revision != d.ServiceRevision+1 {
		t.Fatal("template did not keep services and budget consistent")
	}
	bigger := create("大盘", 6, 70, 2, 60, "")
	update(bigger, get().ServiceRevision, "")
	d = get()
	if *d.Account.Limits.GPUStandard != 2 || d.MonthlyCredits != 60 || *d.Account.Limits.HomeBytes != 70*engine.GiB {
		t.Fatal("growth not applied")
	}
	update(second, 0, "")
	var count int
	must(st.Pool().QueryRow(ctx, `SELECT count(*) FROM storage_tasks WHERE coder_user_id=$1 AND quota_bytes=$2 AND status='PENDING'`, owner, 70*engine.GiB).Scan(&count))
	if count != 1 || *get().Account.Limits.HomeBytes != 70*engine.GiB {
		t.Fatal("pending resize replaced or duplicated")
	}
	_, err = st.ChangeResourceTemplate(ctx, owner, bigger, nil)
	if err == nil {
		t.Fatal("non-admin could archive")
	}
	_, err = st.ChangeResourceTemplate(ctx, admin, bigger, nil)
	must(err)
	update(bigger, 0, "template_changed")
	if *get().Account.Limits.GPUStandard != 2 {
		t.Fatal("archiving rewrote an account")
	}
}

func TestResourceTemplateConcurrentEditors(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	admin := uuid.New()
	if err := st.BootstrapAdmin(ctx, admin, "manager"); err != nil {
		t.Fatal(err)
	}
	spec := store.TemplateSpec{Name: "教学", Cores: 2, MemoryGiB: 8, Workspaces: 1, HomeGiB: 20}
	row, err := st.ChangeResourceTemplate(ctx, admin, store.TemplateRef{ID: uuid.New()}, &spec)
	if err != nil {
		t.Fatal(err)
	}
	results := make(chan error, 2)
	for _, n := range []int{11, 12} {
		go func() {
			next := spec
			next.MonthlyCredits = n
			_, err := st.ChangeResourceTemplate(ctx, admin, row.TemplateRef, &next)
			results <- err
		}()
	}
	wins := 0
	for range 2 {
		err := <-results
		if err == nil {
			wins++
			continue
		}
		var problem *model.Error
		if !errors.As(err, &problem) || problem.Details["reason"] != "template_changed" {
			t.Fatal(err)
		}
	}
	if wins != 1 {
		t.Fatal("concurrent replacement accepted twice")
	}
	list, err := st.ResourceTemplates(ctx)
	if err != nil || len(list) != 1 || list[0].Revision != 2 {
		t.Fatal("wrong active version", err)
	}
}
