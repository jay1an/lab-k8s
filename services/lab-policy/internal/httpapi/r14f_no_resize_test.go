package httpapi_test

import (
	"context"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR14FLegacyPendingTargetUpdatesProvisionNotResize(t *testing.T) {
	e := newEnv(t)
	uid := uuid.New()
	session := e.login(t, coder.User{ID: uid, Username: "legacy-target-review", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", session, nil); code != http.StatusOK {
		t.Fatalf("me status %d", code)
	}
	ctx := context.Background()
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET home_bytes=$2 WHERE coder_user_id=$1`, uid, int64(100<<30)); err != nil {
		t.Fatal(err)
	}
	home, err := e.st.RequestHomeProvision(ctx, uid, uid, nil, e.now)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET hard_limit_bytes=$2, enforce='unknown' WHERE coder_user_id=$1`, uid, int64(100<<30)); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `DELETE FROM schema_migrations WHERE version>5`); err != nil {
		t.Fatal(err)
	}
	if err := e.st.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	target := int64(64 << 20)
	if err := e.st.UpdateSubject(ctx, uid, uid, store.SubjectPatch{
		ExpectedRevision: settingsVersion(t, e, uid), Limits: model.BudgetEdit{"home_bytes": &target}, Reason: "legacy target"}, e.now); err != nil {
		t.Fatal(err)
	}
	var operation string
	var quota int64
	if err := e.st.Pool().QueryRow(ctx, `SELECT operation, quota_bytes FROM storage_tasks
		WHERE coder_user_id=$1 AND status IN ('PENDING','LEASED')`, uid).Scan(&operation, &quota); err != nil {
		t.Fatal(err)
	}
	if operation != "provision" || quota != target {
		t.Fatalf("legacy pending changed to %s/%d", operation, quota)
	}
	if home.ProvisionTaskID == nil {
		t.Fatal("setup lost pending task")
	}
	after, err := e.st.GetHome(ctx, uid)
	if err != nil {
		t.Fatal(err)
	}
	if after.HardLimitBytes != nil {
		t.Fatalf("legacy target became actual quota: %+v", after)
	}
}
