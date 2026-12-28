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

func TestR21LonghornHomeFlow(t *testing.T) {
	t.Setenv("LAB_HOME_BACKUP_TARGET", "nfs://test-home-backup")
	e := newEnv(t)
	ctx := context.Background()
	admin, owner, other := uuid.New(), uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "lh-admin", Status: "active"})
	ownerTok := e.login(t, coder.User{ID: owner, Username: "lh-owner", Status: "active"})
	otherTok := e.login(t, coder.User{ID: other, Username: "lh-other", Status: "active"})
	for _, tok := range []string{adminTok, ownerTok, otherTok} {
		if c, b := e.userDo(t, "GET", "/api/v2/lab/platform/me", tok, nil); c != 200 {
			t.Fatalf("me %d %s", c, b)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "lh-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RegisterHomeIdentity(ctx, owner, 10001, 10001, "lh-owner", e.now); err != nil {
		t.Fatal(err)
	}
	limit := int64(1 << 30)
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/admin/users/"+owner.String()+"/home", adminTok,
		map[string]any{"requested_bytes": limit, "backend_kind": "longhorn"}); c != http.StatusAccepted {
		t.Fatalf("provision request: %d %s", c, b)
	}
	// Pending Home must already identify Longhorn and carry the approved target.
	c, b := e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil)
	if c != 200 {
		t.Fatalf("desired-state: %d %s", c, b)
	}
	var ds struct {
		Users []struct {
			UserID uuid.UUID      `json:"user_id"`
			Home   map[string]any `json:"home"`
			Quota  map[string]any `json:"quota"`
		} `json:"users"`
	}
	if err := json.Unmarshal(b, &ds); err != nil {
		t.Fatal(err)
	}
	for _, u := range ds.Users {
		if u.UserID != owner {
			continue
		}
		if u.Home["backend_kind"] != "longhorn" || u.Home["storage_class"] != "lab-home-longhorn" ||
			u.Home["csi_driver"] != "driver.longhorn.io" || u.Home["requested_bytes"] != float64(limit) ||
			u.Quota["home_storage_bytes"] != float64(limit) {
			t.Fatalf("pending Longhorn desired: home=%v quota=%v", u.Home, u.Quota)
		}
	}
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: owner,
		Namespace: model.NamespaceFor(owner), Ready: true, Applied: 4, Revision: 1}, e.now); err != nil {
		t.Fatal(err)
	}
	if c, b := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken, map[string]any{"worker_id": "old-nas"}); c != 200 || !strings.Contains(string(b), `"task":null`) {
		t.Fatalf("old NAS executor consumed Longhorn task: %d %s", c, b)
	}
	c, b = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken, map[string]any{"worker_id": "w3-longhorn", "backend_kind": "longhorn"})
	if c != 200 {
		t.Fatalf("claim: %d %s", c, b)
	}
	var claim struct {
		Task *model.StorageTask `json:"task"`
	}
	_ = json.Unmarshal(b, &claim)
	if claim.Task == nil {
		t.Fatalf("no task: %s", b)
	}
	disk := uuid.NewString()
	volume := "pvc-" + uuid.NewString()
	report := map[string]any{"task_id": claim.Task.TaskID, "coder_user_id": owner,
		"namespace": model.NamespaceFor(owner), "attempt": claim.Task.Attempt,
		"lease_id": claim.Task.LeaseID, "worker_id": "w3-longhorn", "status": "READY",
		"claim": model.HomeClaim(owner), "volume": volume,
		"uid": 10001, "gid": 10001, "hard_limit_bytes": limit, "used_bytes": nil,
		"enforce": "longhorn", "namespace_ready": true, "home_ready": true, "backend_kind": "longhorn",
		"longhorn": map[string]any{"storage_class": "lab-home-longhorn", "csi_driver": "driver.longhorn.io",
			"pvc_uid": disk, "pv_name": volume, "access_mode": "RWX",
			"bound": true, "capacity_bytes": limit, "filesystem": "ext4"}}
	path := "/internal/v1/storage/tasks/" + claim.Task.TaskID.String() + "/report"
	reject := func(reason string) {
		t.Helper()
		if c, b := e.serviceDo(t, "POST", path, storageToken, report); c != 409 {
			t.Fatalf("%s: expected 409, got %d %s", reason, c, b)
		}
	}
	reject("ready before initialization")
	initialize := func(d string, want int) {
		t.Helper()
		c, b := e.serviceDo(t, "POST", "/internal/v1/storage/tasks/"+claim.Task.TaskID.String()+"/init", storageToken,
			map[string]any{"owner_id": owner, "attempt": claim.Task.Attempt, "lease_id": claim.Task.LeaseID, "pvc_uid": d, "uid": 10001, "gid": 10001})
		if c != want {
			t.Fatalf("init got %d %s want %d", c, b, want)
		}
	}
	initialize(disk, 200)
	initialize(disk, 200)
	initialize(uuid.NewString(), 409)
	report["volume"] = "old-volume"
	reject("different PV and report volume")
	report["volume"] = volume
	report["project_id"] = 100002
	reject("NFS project in Longhorn report")
	delete(report, "project_id")
	report["backend_kind"] = "nfs"
	reject("wrong backend")
	report["backend_kind"] = "longhorn"
	report["longhorn"].(map[string]any)["pvc_uid"] = uuid.NewString()
	reject("different PVC")
	report["longhorn"].(map[string]any)["pvc_uid"] = disk
	if c, b := e.serviceDo(t, "POST", path, storageToken, report); c != 200 {
		t.Fatalf("report: %d %s", c, b)
	}
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", ownerTok, nil)
	if code != 200 || !strings.Contains(string(body), `"kind":"longhorn"`) || !strings.Contains(string(body), `"used_bytes":null`) {
		t.Fatalf("home ready: %d %s", code, body)
	}
	// Another account cannot overwrite the terminal result.
	report2 := map[string]any{}
	for k, v := range report {
		report2[k] = v
	}
	report2["coder_user_id"] = other
	if c, _ := e.serviceDo(t, "POST", path, storageToken, report2); c != http.StatusForbidden && c != http.StatusConflict {
		t.Fatalf("wrong owner report = %d", c)
	}
	// Grow-only resize: requested is visible while hard/effective stays old.
	grow := int64(2 << 30)
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/admin/users/"+owner.String()+"/home", adminTok,
		map[string]any{"requested_bytes": grow, "backend_kind": "longhorn"}); c != http.StatusAccepted {
		t.Fatalf("grow request: %d %s", c, b)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me/home", ownerTok, nil)
	if code != 200 || !strings.Contains(string(body), `"requested_bytes":2147483648`) || !strings.Contains(string(body), `"hard_limit_bytes":1073741824`) {
		t.Fatalf("resize pending: %d %s", code, body)
	}
	c, b = e.serviceDo(t, "POST", "/internal/v1/storage/tasks/claim", storageToken, map[string]any{"worker_id": "w3-longhorn", "backend_kind": "longhorn"})
	if c != 200 {
		t.Fatalf("resize claim: %d %s", c, b)
	}
	var rc struct {
		Task *model.StorageTask `json:"task"`
	}
	_ = json.Unmarshal(b, &rc)
	if rc.Task == nil || rc.Task.Operation != "resize" {
		t.Fatalf("resize task: %s", b)
	}
	report["task_id"] = rc.Task.TaskID
	report["attempt"] = rc.Task.Attempt
	report["lease_id"] = rc.Task.LeaseID
	report["hard_limit_bytes"] = grow
	report["longhorn"].(map[string]any)["capacity_bytes"] = grow
	path = "/internal/v1/storage/tasks/" + rc.Task.TaskID.String() + "/report"
	if c, b := e.serviceDo(t, "POST", path, storageToken, report); c != 200 {
		t.Fatalf("resize report: %d %s", c, b)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me/home", ownerTok, nil)
	if code != 200 || !strings.Contains(string(body), `"hard_limit_bytes":2147483648`) {
		t.Fatalf("resize ready: %d %s", code, body)
	}
	// Auto settings are projected to Runtime; manual backup is claim/report fenced.
	if c, b := e.userDo(t, "PUT", "/api/v2/lab/platform/me/home/backup-settings", ownerTok,
		map[string]any{"enabled": true, "frequency": "daily"}); c != 200 {
		t.Fatalf("backup settings: %d %s", c, b)
	}
	c, b = e.serviceDo(t, "GET", "/internal/v1/runtime/desired-state", runtimeToken, nil)
	if c != 200 || !strings.Contains(string(b), `"backup_enabled":true`) || !strings.Contains(string(b), `"backup_frequency":"daily"`) {
		t.Fatalf("desired backup settings: %d %s", c, b)
	}
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/me/home/backups", ownerTok, nil); c != http.StatusAccepted {
		t.Fatalf("request backup: %d %s", c, b)
	}
	c, b = e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/claim", storageToken,
		map[string]any{"worker_id": "w3-longhorn", "backend_kind": "longhorn"})
	if c != 200 {
		t.Fatalf("backup claim: %d %s", c, b)
	}
	var bc struct {
		Task *struct {
			BackupID uuid.UUID `json:"backup_id"`
			OwnerID  uuid.UUID `json:"owner_id"`
			Attempt  int       `json:"attempt"`
			LeaseID  uuid.UUID `json:"lease_id"`
			WorkerID string    `json:"worker_id"`
		} `json:"task"`
	}
	_ = json.Unmarshal(b, &bc)
	if bc.Task == nil {
		t.Fatalf("no backup task: %s", b)
	}
	completed := time.Now().UTC()
	bodyReport := map[string]any{"owner_id": bc.Task.OwnerID, "attempt": bc.Task.Attempt + 1,
		"lease_id": bc.Task.LeaseID, "worker_id": "wrong", "status": "READY", "generation": "gen-1",
		"consistency_mode": "snapshot", "source_snapshot_at": completed.Add(-time.Minute).Format(time.RFC3339),
		"completed_at": completed.Format(time.RFC3339)}
	pathB := "/internal/v1/storage/home/backups/" + bc.Task.BackupID.String() + "/report"
	if c, _ := e.serviceDo(t, "POST", pathB, storageToken, bodyReport); c != http.StatusConflict {
		t.Fatalf("wrong lease backup report = %d", c)
	}
	bodyReport["attempt"] = bc.Task.Attempt
	bodyReport["worker_id"] = bc.Task.WorkerID
	if c, b := e.serviceDo(t, "POST", pathB, storageToken, bodyReport); c != 200 {
		t.Fatalf("backup report: %d %s", c, b)
	}
	c, b = e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backup-settings", ownerTok, nil)
	if c != 200 || !strings.Contains(string(b), `"last_success_at":"`+completed.Format(time.RFC3339)) {
		t.Fatalf("backup success time: %d %s (want %s)", c, b, completed.Format(time.RFC3339))
	}
}
