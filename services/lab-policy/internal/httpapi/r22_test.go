package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

func TestR22TwoNewMembersLonghornHomeAndBackupIsolation(t *testing.T) {
	t.Setenv("LAB_HOME_BACKUP_TARGET", "nfs://192.168.1.201:/nas/longhorn-backup")
	e := newEnv(t)
	ctx := context.Background()
	admin, a, b := uuid.New(), uuid.New(), uuid.New()
	at := e.login(t, coder.User{ID: admin, Username: "r22-admin", Status: "active"})
	ta := e.login(t, coder.User{ID: a, Username: "r22-a", Status: "active"})
	tb := e.login(t, coder.User{ID: b, Username: "r22-b", Status: "active"})
	for _, tok := range []string{at, ta, tb} {
		if c, body := e.userDo(t, "GET", "/api/v2/lab/platform/me", tok, nil); c != 200 {
			t.Fatalf("me: %d %s", c, body)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "r22-admin"); err != nil {
		t.Fatal(err)
	}
	type member struct {
		tok      string
		id       uuid.UUID
		uid, gid int
		bytes    int64
		cpu      int64
		ws       int
	}
	members := []member{{ta, a, 21001, 21001, 1 << 30, 2000, 2}, {tb, b, 21002, 21002, 2 << 30, 1000, 1}}
	for _, m := range members {
		body := map[string]any{"reason": "r22 pilot", "limits": map[string]any{
			"cpu_millicores": m.cpu, "memory_bytes": int64(2 << 30), "gpu_standard": 0,
			"gpu_premium": 0, "max_workspaces": m.ws, "scratch_bytes": 0, "home_bytes": m.bytes}}
		body["expected_revision"] = memberSettings(t, e, "/api/v2/lab/platform/admin/users/"+m.id.String(), at).Revision
		if c, body := e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+m.id.String()+"/settings", at, body); c != 200 {
			t.Fatalf("budget %d: %d %s", m.uid, c, body)
		}
		if c, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/identities", storageToken,
			map[string]any{"owner_id": m.id, "uid": m.uid, "gid": m.gid, "linux_username": "r22-" + m.id.String()[:8]}); c != 201 {
			t.Fatalf("identity: %d %s", c, body)
		}
		if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: m.id,
			Namespace: model.NamespaceFor(m.id), Ready: true, Applied: 4, Revision: 1}, e.now); err != nil {
			t.Fatal(err)
		}
		if c, body := e.userDo(t, "POST", "/api/v2/lab/platform/admin/users/"+m.id.String()+"/home", at,
			map[string]any{"requested_bytes": m.bytes, "backend_kind": "longhorn"}); c != http.StatusAccepted {
			t.Fatalf("home request: %d %s", c, body)
		}
	}
	// Both pending Homes are Longhorn, with independent requested targets in desired.
	c, body := e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil)
	if c != 200 {
		t.Fatalf("desired: %d %s", c, body)
	}
	for _, m := range members {
		if !strings.Contains(string(body), m.id.String()) || !strings.Contains(string(body), `"backend_kind":"longhorn"`) {
			t.Fatalf("desired missing member %s: %s", m.id, body)
		}
	}
	for _, m := range members {
		c, body := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken,
			map[string]any{"worker_id": "w3-r22", "backend_kind": "longhorn"})
		if c != 200 {
			t.Fatalf("claim: %d %s", c, body)
		}
		var claim struct {
			Task *model.StorageTask `json:"task"`
		}
		_ = json.Unmarshal(body, &claim)
		if claim.Task == nil || claim.Task.CoderUserID != m.id {
			t.Fatalf("claim owner: %s", body)
		}
		pvcUID := uuid.New().String()
		volume := "pvc-" + uuid.NewString()
		if c, body := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/"+claim.Task.TaskID.String()+"/init", storageToken,
			map[string]any{"owner_id": m.id, "attempt": claim.Task.Attempt, "lease_id": claim.Task.LeaseID,
				"pvc_uid": pvcUID, "uid": m.uid, "gid": m.gid}); c != 200 {
			t.Fatalf("init: %d %s", c, body)
		}
		report := map[string]any{"task_id": claim.Task.TaskID, "coder_user_id": m.id,
			"namespace": model.NamespaceFor(m.id), "attempt": claim.Task.Attempt, "lease_id": claim.Task.LeaseID,
			"worker_id": "w3-r22", "status": "READY", "claim": model.HomeClaim(m.id), "volume": volume,
			"uid": m.uid, "gid": m.gid, "hard_limit_bytes": m.bytes, "used_bytes": nil,
			"enforce": "longhorn", "namespace_ready": true, "home_ready": true, "backend_kind": "longhorn",
			"longhorn": map[string]any{"storage_class": "lab-home-longhorn", "csi_driver": "driver.longhorn.io",
				"pvc_uid": pvcUID, "pv_name": volume, "access_mode": "RWX", "bound": true,
				"capacity_bytes": m.bytes, "filesystem": "ext4"}}
		if c, body := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/"+claim.Task.TaskID.String()+"/report", storageToken, report); c != 200 {
			t.Fatalf("home report: %d %s", c, body)
		}
		if c, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", m.tok, nil); c != 200 ||
			!strings.Contains(string(body), `"status":"READY"`) {
			t.Fatalf("home ready: %d %s", c, body)
		}
	}
	// Cross-owner: B cannot change A's Home, and B's backup list never shows A.
	if c, _ := e.userDo(t, "POST", "/api/v2/lab/platform/admin/users/"+a.String()+"/home", tb,
		map[string]any{"requested_bytes": int64(3 << 30)}); c != http.StatusForbidden {
		t.Fatalf("member changed another home: %d", c)
	}
	if c, body := e.userDo(t, "POST", "/api/v2/lab/platform/me/home/backups", ta, nil); c != http.StatusAccepted {
		t.Fatalf("backup: %d %s", c, body)
	}
	c, body = e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/claim", storageToken,
		map[string]any{"worker_id": "w3-r22", "backend_kind": "longhorn"})
	if c != 200 {
		t.Fatalf("backup claim: %d %s", c, body)
	}
	var bt struct {
		Task *struct {
			BackupID string `json:"backup_id"`
			OwnerID  string `json:"owner_id"`
			WorkerID string `json:"worker_id"`
			Attempt  int    `json:"attempt"`
			LeaseID  string `json:"lease_id"`
		} `json:"task"`
	}
	_ = json.Unmarshal(body, &bt)
	if bt.Task == nil || bt.Task.OwnerID != a.String() {
		t.Fatalf("wrong backup owner: %s", body)
	}
	completed := time.Now().UTC()
	report := map[string]any{"owner_id": bt.Task.OwnerID, "attempt": bt.Task.Attempt, "lease_id": bt.Task.LeaseID,
		"worker_id": bt.Task.WorkerID, "status": "READY", "generation": "gen-r22",
		"consistency_mode": "snapshot", "source_snapshot_at": completed.Add(-time.Minute).Format(time.RFC3339),
		"completed_at": completed.Format(time.RFC3339)}
	if c, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/"+bt.Task.BackupID+"/report", storageToken, report); c != 200 {
		t.Fatalf("backup report: %d %s", c, body)
	}
	if c, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backups", tb, nil); c != 200 || strings.Contains(string(body), bt.Task.BackupID) {
		t.Fatalf("cross-owner backup leak: %d %s", c, body)
	}
	// A failed next backup does not move A's last_success_at.
	if c, body := e.userDo(t, "POST", "/api/v2/lab/platform/me/home/backups", ta, nil); c != http.StatusAccepted {
		t.Fatalf("second backup: %d %s", c, body)
	}
	c, body = e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/claim", storageToken,
		map[string]any{"worker_id": "w3-r22", "backend_kind": "longhorn"})
	if c != 200 {
		t.Fatalf("second claim: %d %s", c, body)
	}
	// Decode the fields explicitly (the anonymous struct above is only for compile brevity).
	var obj map[string]any
	_ = json.Unmarshal(body, &obj)
	taskMap, _ := obj["task"].(map[string]any)
	bid, _ := taskMap["backup_id"].(string)
	owner, _ := taskMap["owner_id"].(string)
	worker, _ := taskMap["worker_id"].(string)
	lease, _ := taskMap["lease_id"].(string)
	attempt := int(taskMap["attempt"].(float64))
	if c, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/"+bid+"/report", storageToken,
		map[string]any{"owner_id": owner, "attempt": attempt, "lease_id": lease, "worker_id": worker,
			"status": "FAILED", "error_code": "BACKUP_FAILED", "error_message": "synthetic"}); c != 200 {
		t.Fatalf("failed backup report: %d %s", c, body)
	}
	if c, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backup-settings", ta, nil); c != 200 ||
		!strings.Contains(string(body), `"last_success_at":"`+completed.Format(time.RFC3339)) {
		t.Fatalf("failed backup moved last_success: %d %s", c, body)
	}
}
