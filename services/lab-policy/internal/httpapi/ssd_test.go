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

func TestR16SSDPublicAndTaskFlow(t *testing.T) {
	e := newEnv(t)
	admin, member, other := uuid.New(), uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "ssd-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "ssd-member", Status: "active"})
	otherTok := e.login(t, coder.User{ID: other, Username: "ssd-other", Status: "active"})
	for _, tok := range []string{adminTok, memberTok, otherTok} {
		if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", tok, nil); code != 200 {
			t.Fatal("me")
		}
	}
	if err := e.st.BootstrapAdmin(context.Background(), admin, "ssd-admin"); err != nil {
		t.Fatal(err)
	}
	// Initial no-space response is 200 NOT_CONFIGURED, not 404/zero.
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd", memberTok, nil)
	if code != 200 || !contains(string(body), "NOT_CONFIGURED") {
		t.Fatalf("initial ssd = %d %s", code, body)
	}
	if code, _ := e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+member.String()+"/ssd", memberTok, map[string]any{"desired_bytes": 1 << 30}); code != http.StatusForbidden {
		t.Fatalf("member desired = %d", code)
	}
	registerTestSSDIdentity(t, e, member)
	code, body = e.userDo(t, "PATCH", "/api/v2/lab/platform/admin/users/"+member.String()+"/ssd", adminTok, map[string]any{"desired_bytes": 1 << 30, "reason": "test"})
	if code != 200 || !contains(string(body), "PENDING") {
		t.Fatalf("desired = %d %s", code, body)
	}
	if code, _ := e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", memberTok, nil); code != http.StatusConflict {
		t.Fatalf("sync before ready = %d", code)
	}
	// Storage role claims and reports the provision task.
	code, body = e.serviceDo(t, "POST", "/internal/v1/storage/ssd/tasks/claim", storageToken, map[string]string{"worker_id": "w1"})
	if code != 200 || !contains(string(body), "provision") {
		t.Fatalf("claim = %d %s", code, body)
	}
	var claimed struct {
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
	_ = json.Unmarshal(body, &claimed)
	report := map[string]any{"task_id": claimed.Task.TaskID, "owner_id": claimed.Task.OwnerID,
		"revision": claimed.Task.Revision, "attempt": claimed.Task.Attempt,
		"lease_id": claimed.Task.LeaseID, "worker_id": "w1", "status": "READY",
		"effective_bytes": int64(1 << 30), "used_bytes": int64(0),
		"backend_evidence": testBackendEvidence()}
	if code, body := e.serviceDo(t, "POST", "/internal/v1/storage/ssd/tasks/"+claimed.Task.TaskID.String()+"/report", storageToken, report); code != 200 {
		t.Fatalf("report = %d %s", code, body)
	}
	if code, body := e.serviceDo(t, "POST", "/internal/v1/runtime/ssd/spaces/"+claimed.Task.SpaceID.String()+"/binding-status", runtimeToken,
		testBindingPayload(t, e, claimed.Task.OwnerID, claimed.Task.Revision)); code != 200 {
		t.Fatalf("binding = %d %s", code, body)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd", memberTok, nil)
	if code != 200 || !contains(string(body), "READY") || !contains(string(body), "1073741824") {
		t.Fatalf("ready ssd = %d %s", code, body)
	}
	// Another user must not see member's space.
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd", otherTok, nil)
	if code != 200 || contains(string(body), "READY") || !contains(string(body), "NOT_CONFIGURED") {
		t.Fatalf("other ssd = %d %s", code, body)
	}
	// Manual sync creates one active task; replay returns the same one.
	if code, body := e.userDo(t, "PUT", "/api/v2/lab/platform/me/ssd/sync-settings", memberTok, map[string]any{"enabled": true, "frequency": "daily"}); code != 200 {
		t.Fatalf("settings = %d %s", code, body)
	}
	code, body = e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", memberTok, nil)
	if code != http.StatusAccepted {
		t.Fatalf("sync = %d %s", code, body)
	}
	var syncTask struct {
		TaskID uuid.UUID `json:"task_id"`
	}
	_ = json.Unmarshal(body, &syncTask)
	code, body = e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", memberTok, nil)
	if code != http.StatusAccepted || !contains(string(body), syncTask.TaskID.String()) {
		t.Fatalf("sync replay = %d %s", code, body)
	}
	code, body = e.serviceDo(t, "POST", "/internal/v1/storage/ssd/tasks/claim", storageToken, map[string]string{"worker_id": "w1"})
	var syncClaimed struct {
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
	_ = json.Unmarshal(body, &syncClaimed)
	if code != 200 || syncClaimed.Task.TaskID != syncTask.TaskID {
		t.Fatalf("sync claim = %d %s", code, body)
	}
	if code, body := e.serviceDo(t, "POST", "/internal/v1/storage/ssd/tasks/"+syncTask.TaskID.String()+"/report", storageToken, map[string]any{
		"task_id": syncTask.TaskID, "owner_id": syncClaimed.Task.OwnerID, "revision": syncClaimed.Task.Revision,
		"attempt": syncClaimed.Task.Attempt, "lease_id": syncClaimed.Task.LeaseID,
		"worker_id": "w1", "status": "READY", "backend_evidence": testBackendEvidence(),
		"backup_generation": "gen-1", "consistency_mode": "snapshot",
		"source_snapshot_at": time.Now().UTC().Format(time.RFC3339),
		"completed_at":       time.Now().UTC().Format(time.RFC3339)}); code != 200 {
		t.Fatalf("sync report = %d %s", code, body)
	}
}
