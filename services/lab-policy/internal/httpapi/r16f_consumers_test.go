package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

type r16fClaim struct {
	Task struct {
		TaskID    uuid.UUID `json:"task_id"`
		SpaceID   uuid.UUID `json:"space_id"`
		OwnerID   uuid.UUID `json:"owner_id"`
		Operation string    `json:"operation"`
		Revision  int64     `json:"revision"`
		Attempt   int       `json:"attempt"`
		LeaseID   uuid.UUID `json:"lease_id"`
	} `json:"task"`
}

func r16fSetup(t *testing.T) (*env, string, string, uuid.UUID) {
	t.Helper()
	e := newEnv(t)
	admin, owner := uuid.New(), uuid.New()
	at := e.login(t, coder.User{ID: admin, Username: "r16f-admin", Status: "active"})
	mt := e.login(t, coder.User{ID: owner, Username: "r16f-member", Status: "active"})
	for _, token := range []string{at, mt} {
		if c, b := e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil); c != 200 {
			t.Fatalf("me: %d %s", c, b)
		}
	}
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r16f-admin"); err != nil {
		t.Fatal(err)
	}
	registerTestSSDIdentity(t, e, owner)
	if c, b := e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+owner.String()+"/ssd", at, map[string]any{"desired_bytes": int64(1 << 30), "reason": "review"}); c != 200 {
		t.Fatalf("desired: %d %s", c, b)
	}
	return e, at, mt, owner
}

func r16fClaimTask(t *testing.T, e *env) r16fClaim {
	t.Helper()
	c, b := e.serviceDo(t, "POST", "/internal/v1/storage/ssd/tasks/claim", storageToken, map[string]any{"worker_id": "r16f-worker"})
	var task r16fClaim
	if c != 200 {
		t.Fatalf("claim: %d %s", c, b)
	}
	if err := json.Unmarshal(b, &task); err != nil || task.Task.TaskID == uuid.Nil {
		t.Fatalf("invalid claim: %s", b)
	}
	return task
}

func r16fReport(t *testing.T, e *env, c r16fClaim, status string, effective int64) (int, []byte) {
	t.Helper()
	body := map[string]any{"task_id": c.Task.TaskID, "owner_id": c.Task.OwnerID, "revision": c.Task.Revision,
		"attempt": c.Task.Attempt, "lease_id": c.Task.LeaseID, "worker_id": "r16f-worker", "status": status}
	if effective > 0 {
		body["effective_bytes"] = effective
		body["used_bytes"] = 0
	}
	if status == "READY" && c.Task.Operation == "sync" {
		body["backup_generation"] = "gen-1"
		body["consistency_mode"] = "snapshot"
		body["source_snapshot_at"] = time.Now().UTC().Format(time.RFC3339)
		body["completed_at"] = time.Now().UTC().Format(time.RFC3339)
	}
	if status == "READY" && c.Task.Operation != "sync" {
		body["backend_evidence"] = testBackendEvidence()
	}
	code, raw := e.serviceDo(t, "POST", "/internal/v1/storage/ssd/tasks/"+c.Task.TaskID.String()+"/report", storageToken, body)
	if code == 200 && status == "READY" && c.Task.Operation != "sync" {
		e.serviceDo(t, "POST", "/internal/v1/runtime/ssd/spaces/"+c.Task.SpaceID.String()+"/binding-status", runtimeToken,
			testBindingPayload(t, e, c.Task.OwnerID, c.Task.Revision))
	}
	return code, raw
}

func r16fReady(t *testing.T, e *env) {
	t.Helper()
	if c, b := r16fReport(t, e, r16fClaimTask(t, e), "READY", 1<<30); c != 200 {
		t.Fatalf("ready: %d %s", c, b)
	}
}

func TestCoordinatorR16FSettingsExposeTheActiveTask(t *testing.T) {
	e, _, mt, _ := r16fSetup(t)
	r16fReady(t, e)
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", mt, nil); c != 202 {
		t.Fatalf("sync: %d %s", c, b)
	}
	c, b := e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd/sync-settings", mt, nil)
	var settings map[string]any
	_ = json.Unmarshal(b, &settings)
	if c != 200 || settings["active_task"] == nil {
		t.Fatalf("the actual portal response lost the pending task: %d %s", c, b)
	}
}

func TestCoordinatorR16FFailedBackupKeepsSSDReadyAndRetryable(t *testing.T) {
	e, _, mt, _ := r16fSetup(t)
	r16fReady(t, e)
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", mt, nil); c != 202 {
		t.Fatalf("sync: %d %s", c, b)
	}
	if c, b := r16fReport(t, e, r16fClaimTask(t, e), "FAILED", 0); c != 200 {
		t.Fatalf("failure report: %d %s", c, b)
	}
	_, b := e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd", mt, nil)
	var space map[string]any
	_ = json.Unmarshal(b, &space)
	if space["status"] != "READY" {
		t.Errorf("a backup failure disabled the independent SSD: %s", b)
	}
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", mt, nil); c != 202 {
		t.Errorf("backup cannot be retried: %d %s", c, b)
	}
}

func TestCoordinatorR16FProvisionRouteExistsForThePortal(t *testing.T) {
	e, at, _, owner := r16fSetup(t)
	c, b := e.userDo(t, "POST", "/api/v2/lab/platform/admin/users/"+owner.String()+"/ssd/provision", at, nil)
	if c != http.StatusAccepted {
		t.Fatalf("documented portal provision/retry endpoint: %d %s", c, b)
	}
}

func TestCoordinatorR16FNewDesiredFencesOldProvisionReport(t *testing.T) {
	e, at, mt, owner := r16fSetup(t)
	old := r16fClaimTask(t, e)
	if c, b := e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+owner.String()+"/ssd", at, map[string]any{"desired_bytes": int64(2 << 30), "reason": "new revision"}); c != 200 {
		t.Fatalf("new desired: %d %s", c, b)
	}
	c, b := r16fReport(t, e, old, "READY", 1<<30)
	if c != http.StatusConflict {
		t.Errorf("old configuration report was not fenced: %d %s", c, b)
	}
	_, b = e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd", mt, nil)
	var space map[string]any
	_ = json.Unmarshal(b, &space)
	if space["status"] == "READY" {
		t.Errorf("obsolete provision task marked new desired READY: %s", b)
	}
}

func TestCoordinatorR16FFirstManualSyncPersistsSuccessWithoutSavingSettings(t *testing.T) {
	e, _, mt, _ := r16fSetup(t)
	r16fReady(t, e)
	if c, b := e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", mt, nil); c != 202 {
		t.Fatalf("sync: %d %s", c, b)
	}
	if c, b := r16fReport(t, e, r16fClaimTask(t, e), "READY", 1<<30); c != 200 {
		t.Fatalf("sync report: %d %s", c, b)
	}
	c, b := e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd/sync-settings", mt, nil)
	var settings map[string]any
	_ = json.Unmarshal(b, &settings)
	if c != 200 || settings["last_success_at"] == nil {
		t.Fatalf("successful first manual backup has no persisted success time: %d %s", c, b)
	}
}
