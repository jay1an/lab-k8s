package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR14FUpgradeKeepsActualHomeInAdjustment(t *testing.T) {
	e := newEnv(t)
	uid := uuid.New()
	session := e.login(t, coder.User{ID: uid, Username: "legacy-actual-review", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", session, nil); code != http.StatusOK {
		t.Fatalf("initial me status %d", code)
	}
	ctx := context.Background()
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET home_bytes=$2 WHERE coder_user_id=$1`, uid, int64(32<<20)); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, uid)
	volume := "lab-home-" + uid.String()
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='PROVISIONING', hard_limit_bytes=$2,
		enforce='project-quota', volume_name=$3, uid=10001, gid=10001, project_id=100001
		WHERE coder_user_id=$1`, uid, int64(10<<30), volume); err != nil {
		t.Fatal(err)
	}
	target := int64(64 << 20)
	if err := e.st.UpdateSubject(ctx, uid, uid, store.SubjectPatch{
		ExpectedRevision: settingsVersion(t, e, uid), Limits: model.BudgetEdit{"home_bytes": &target}, Reason: "r14f positive"}, e.now); err != nil {
		t.Fatal(err)
	}
	before, err := e.st.GetHome(ctx, uid)
	if err != nil {
		t.Fatal(err)
	}
	if before.ProvisionTaskID == nil {
		t.Fatal("adjustment task missing")
	}
	taskID := *before.ProvisionTaskID
	if _, err := e.st.Pool().Exec(ctx, `DELETE FROM schema_migrations WHERE version>5`); err != nil {
		t.Fatal(err)
	}
	if err := e.st.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	code, data := e.userDo(t, "GET", "/api/v2/lab/platform/me", session, nil)
	if code != http.StatusOK {
		t.Fatalf("me after upgrade %d", code)
	}
	var view struct {
		Home struct {
			Status string     `json:"status"`
			TaskID *uuid.UUID `json:"provision_task_id"`
			Quota  struct {
				Configured bool   `json:"configured"`
				Hard       *int64 `json:"hard_limit_bytes"`
			} `json:"quota"`
		} `json:"home"`
	}
	if err := json.Unmarshal(data, &view); err != nil {
		t.Fatal(err)
	}
	if !view.Home.Quota.Configured || view.Home.Quota.Hard == nil || *view.Home.Quota.Hard != 10<<30 {
		t.Fatalf("upgrade cleared a confirmed actual home: %+v", view.Home.Quota)
	}
	if view.Home.Status != "PROVISIONING" || view.Home.TaskID == nil || *view.Home.TaskID != taskID {
		t.Fatalf("upgrade changed the adjustment task: %+v", view.Home)
	}
	after, err := e.st.GetHome(ctx, uid)
	if err != nil {
		t.Fatal(err)
	}
	if after.VolumeName != volume || after.UID == nil || *after.UID != 10001 ||
		after.ProjectID == nil || *after.ProjectID != 100001 || after.HardLimitBytes == nil || *after.HardLimitBytes != 10<<30 {
		t.Fatalf("upgrade changed actual identity/volume/quota: %+v", after)
	}
}
