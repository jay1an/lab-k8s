package store_test

import (
	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
	"testing"
)

func TestTrainingBindingLifecycle(t *testing.T) {
	x := training(t)
	admin := uuid.New()
	x.check(x.st.BootstrapAdmin(x.ctx, admin, "account-manager"))
	enabled := func(want bool) {
		t.Helper()
		got, err := x.st.StudentTraining(x.ctx, x.owner)
		x.check(err)
		info, err := x.st.AccountDetails(x.ctx, x.owner)
		x.check(err)
		if got != want || info.TrainingAccess.Enabled != want {
			t.Fatal("inconsistent entitlement", got, info.TrainingAccess)
		}
	}
	enabled(false)
	x.sql(`INSERT INTO training_bindings(owner_id,volume_name,origin,mode)
        SELECT coder_user_id,volume_name,'pilot','shared' FROM homes WHERE coder_user_id=$1`, x.owner)
	enabled(true)
	edit := func(actor uuid.UUID, mode string, revision int64) error {
		return x.st.UpdateSubject(x.ctx, x.owner, actor, store.SubjectPatch{
			ExpectedRevision: settingsVersion(t, x.st, x.owner), Training: &store.TrainingEdit{Mode: mode, Revision: revision}, Reason: "verified member",
		}, x.now)
	}
	if edit(uuid.New(), "single", 1) == nil || edit(admin, "unknown", 1) == nil {
		t.Fatal("invalid switch")
	}
	x.check(edit(admin, "approval", 1))
	if edit(admin, "disabled", 1) == nil {
		t.Fatal("stale write")
	}
	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err == nil {
		t.Fatal("approval was bypassed")
	}
	x.check(edit(admin, "single", 2))
	job, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now)
	x.check(err)
	if edit(admin, "disabled", 3) == nil {
		t.Fatal("active job allowed disabling training")
	}
	_, err = x.st.CancelTraining(x.ctx, x.owner, job.ID, x.now)
	x.check(err)
	x.check(edit(admin, "disabled", 3))
	enabled(false)
	if _, err := x.st.SubmitStudentTraining(x.ctx, x.owner, uuid.New(), x.spec, x.now); err != store.ErrNotFound {
		t.Fatal("disabled account admitted", err)
	}
	x.check(edit(admin, "shared", 4))
	enabled(true)
	x.sql(`UPDATE homes SET volume_name=$2 WHERE coder_user_id=$1`, x.owner, "pvc-"+uuid.NewString())
	enabled(false)
	if edit(admin, "shared", 5) == nil {
		t.Fatal("changed volume accepted old binding")
	}
}

func TestAdministratorTrainingRequiresInstallationAndCurrentRole(t *testing.T) {
	x := training(t)
	x.sql(`INSERT INTO training_bindings(owner_id,volume_name,origin,mode)
        SELECT coder_user_id,volume_name,'administrator','shared' FROM homes WHERE coder_user_id=$1`, x.owner)
	for _, want := range []bool{false, true, false} {
		if want {
			x.check(x.st.BootstrapAdmin(x.ctx, x.owner, "r58-test"))
		}
		got, err := x.st.StudentTraining(x.ctx, x.owner)
		x.check(err)
		if got != want {
			t.Fatal("administrator training", got)
		}
		if want {
			x.sql(`DELETE FROM platform_admins WHERE coder_user_id=$1`, x.owner)
		}
	}
}

func TestStudentServiceAlwaysSupersedesPriorBinding(t *testing.T) {
	x, admin := managedTraining(t, "approval")
	x.sql(`INSERT INTO training_bindings(owner_id,volume_name,origin,mode)
        SELECT coder_user_id,volume_name,'enrollment','shared' FROM homes WHERE coder_user_id=$1`, x.owner)
	user, err := x.st.AccountDetails(x.ctx, x.owner)
	x.check(err)
	if user.TrainingAccess.Mode != "approval" || user.TrainingAccess.Revision != 0 {
		t.Fatal(user.TrainingAccess)
	}
	if err = x.st.UpdateSubject(x.ctx, x.owner, admin, store.SubjectPatch{
		ExpectedRevision: settingsVersion(t, x.st, x.owner), Training: &store.TrainingEdit{Mode: "shared", Revision: 1}, Reason: "test",
	}, x.now); err == nil {
		t.Fatal("overrode student plan")
	}
	x.sql(`UPDATE student_services SET observed='{}' WHERE owner_id=$1`, x.owner)
	if got, err := x.st.StudentTraining(x.ctx, x.owner); err != nil || got {
		t.Fatal("stale binding resurrected", err)
	}
}
