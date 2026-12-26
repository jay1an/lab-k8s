package httpapi_test

import (
	"bytes"
	"encoding/json"
	"net/http"
	"testing"
)

func TestStorageChangesRequireExplicitIntent(t *testing.T) {
	e, admin, member, owner := r16fSetup(t)
	r16fReady(t, e)
	const base = "/api/v2/lab/platform"
	provision := base + "/admin/users/" + owner.String() + "/ssd/provision"
	for _, invalid := range []any{"retry", []string{}, map[string]any{}, map[string]any{"desired_bytes": nil}, map[string]any{"desired_bytes": -1}, map[string]any{"desired_byte": 1 << 30}} {
		if status, _ := e.userDo(t, "POST", provision, admin, invalid); status != http.StatusBadRequest {
			t.Errorf("resize %v returned %d", invalid, status)
		}
	}
	if tasks, err := e.st.ListSSDTasks(t.Context()); err != nil || len(tasks) != 1 || tasks[0].Status != "READY" {
		t.Fatal("invalid resize changed the task queue", err)
	}
	for _, path := range []string{"/me/home/backup-settings", "/me/ssd/sync-settings"} {
		if c, b := e.userDo(t, "PUT", base+path, member, map[string]any{"enabled": true, "frequency": "daily"}); c != 200 {
			t.Fatal(path, c, string(b))
		}
		for _, invalid := range []any{map[string]any{"frequency": "weekly"}, map[string]any{"enabled": nil, "frequency": "manual"}, map[string]any{"enabled": false}, map[string]any{"enabled": false, "frequency": "weekly", "other": 1}} {
			if c, _ := e.userDo(t, "PUT", base+path, member, invalid); c != 400 {
				t.Errorf("%s accepted %v, status %d", path, invalid, c)
			}
		}
		c, b := e.userDo(t, "GET", base+path, member, nil)
		var result struct {
			Enabled   bool
			Frequency string
		}
		if c != 200 || json.Unmarshal(b, &result) != nil || !result.Enabled || result.Frequency != "daily" {
			t.Fatal("unexpected schedule after invalid requests", path, c, string(b))
		}
	}
}

func TestSSDPublicProgressExcludesWorkerDetails(t *testing.T) {
	e, admin, member, _ := r16fSetup(t)
	r16fReady(t, e)
	const base = "/api/v2/lab/platform"
	if c, b := e.userDo(t, "POST", base+"/me/ssd/sync", member, nil); c != 202 {
		t.Fatal(c, string(b))
	}
	claim := r16fClaimTask(t, e)
	if claim.Task.Operation != "sync" {
		t.Fatal("missing active sync")
	}
	for _, req := range []struct {
		method, path, token string
		status              int
	}{
		{"GET", "/me/ssd/sync-settings", member, 200},
		{"POST", "/me/ssd/sync", member, 202},
		{"GET", "/admin/ssd/tasks", admin, 200},
	} {
		c, b := e.userDo(t, req.method, base+req.path, req.token, nil)
		if c != req.status || !bytes.Contains(b, []byte(claim.Task.TaskID.String())) {
			t.Fatal(req.path, c, "missing task progress")
		}
		for _, key := range []string{"lease_id", "lease_until", "execution", "worker_id"} {
			if bytes.Contains(b, []byte(key)) {
				t.Errorf("%s includes worker field %s", req.path, key)
			}
		}
	}
}
