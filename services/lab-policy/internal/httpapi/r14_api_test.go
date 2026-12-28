package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestAdminHomeQuotaRequiresAdminAndQueuesResize(t *testing.T) {
	e := newEnv(t)
	uid := uuid.New()
	member := e.login(t, coder.User{ID: uid, Username: "member-r14", Status: "active"})
	if code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me", member, nil); code != http.StatusOK {
		t.Fatalf("me: %d %s", code, body)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE budgets SET home_bytes=$2 WHERE coder_user_id=$1`, uid, int64(32<<20)); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, uid)
	body := map[string]any{"reason": "r14 test", "limits": map[string]any{
		"home_bytes": int64(64 << 20),
	}}
	code, resp := e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+uid.String()+"/settings", member, body)
	if code != http.StatusForbidden {
		t.Fatalf("member quota patch = %d %s", code, resp)
	}
	if err := e.st.BootstrapAdmin(context.Background(), uid, "member-r14"); err != nil {
		t.Fatal(err)
	}
	body["expected_revision"] = memberSettings(t, e, "/api/v2/lab/platform/admin/users/"+uid.String(), member).Revision
	code, resp = e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+uid.String()+"/settings", member, body)
	if code != http.StatusOK {
		t.Fatalf("admin quota patch = %d %s", code, resp)
	}
	var out struct {
		Home struct {
			Status         string `json:"status"`
			HardLimitBytes *int64 `json:"quota"`
		} `json:"home"`
	}
	_ = json.Unmarshal(resp, &out)
	if out.Home.Status != "PROVISIONING" {
		t.Fatalf("home status = %s, response %s", out.Home.Status, resp)
	}
	var operation string
	var previous int64
	if err := e.st.Pool().QueryRow(context.Background(), `SELECT operation, previous_quota_bytes FROM storage_tasks WHERE coder_user_id=$1`, uid).Scan(&operation, &previous); err != nil {
		t.Fatal(err)
	}
	if operation != "resize" || previous != 10<<30 {
		t.Fatalf("task = %s prev=%d", operation, previous)
	}
}
