package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestCoordinatorUpgradeLegacyPendingDoesNotClaimActualQuota(t *testing.T) {
	e := newEnv(t)
	u := uuid.New()
	session := e.login(t, coder.User{ID: u, Username: "legacy-pending-review", Status: "active"})
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", session, nil); code != http.StatusOK {
		t.Fatalf("initial me status %d", code)
	}
	ctx := context.Background()
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET home_bytes=$2 WHERE coder_user_id=$1`, u, int64(100<<30)); err != nil {
		t.Fatal(err)
	}
	h, err := e.st.RequestHomeProvision(ctx, u, u, nil, e.now)
	if err != nil {
		t.Fatal(err)
	}
	// Restore the shape produced by pre-R14 RequestHomeProvision: target was
	// stored as hard_limit even though no actual identity/export/volume existed.
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET hard_limit_bytes=$2, enforce='unknown',
		uid=NULL, gid=NULL, project_id=NULL, volume_name='' WHERE coder_user_id=$1`, u, int64(100<<30)); err != nil {
		t.Fatal(err)
	}
	// Re-run the upgrade migrations against this synthetic legacy snapshot.
	if _, err := e.st.Pool().Exec(ctx, `DELETE FROM schema_migrations WHERE version>5`); err != nil {
		t.Fatal(err)
	}
	if err := e.st.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	code, data := e.userDo(t, "GET", "/api/v2/lab/platform/me", session, nil)
	if code != http.StatusOK {
		t.Fatalf("me status %d", code)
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
	if view.Home.Quota.Configured || view.Home.Quota.Hard != nil {
		var hard any
		if view.Home.Quota.Hard != nil {
			hard = *view.Home.Quota.Hard
		}
		t.Fatalf("legacy queued target was reported as an actually enforced quota: configured=%v hard=%v", view.Home.Quota.Configured, hard)
	}
	actual, err := e.st.GetHome(ctx, u)
	if err != nil {
		t.Fatal(err)
	}
	if actual.HardLimitBytes != nil {
		t.Fatal("unverified legacy target remains in the actual-quota column")
	}
	var target, queued int64
	if err := e.st.Pool().QueryRow(ctx, `SELECT b.home_bytes, t.quota_bytes FROM budgets b
		JOIN storage_tasks t USING (coder_user_id) WHERE b.coder_user_id=$1 AND t.task_id=$2`, u, h.ProvisionTaskID).Scan(&target, &queued); err != nil {
		t.Fatal(err)
	}
	if target != 100<<30 || queued != 100<<30 {
		t.Fatal("upgrade changed the approved budget or pending task target")
	}
	if view.Home.Status != "PROVISIONING" || view.Home.TaskID == nil || h.ProvisionTaskID == nil || *view.Home.TaskID != *h.ProvisionTaskID {
		t.Fatal("upgrade must retain the real pending task")
	}
}
