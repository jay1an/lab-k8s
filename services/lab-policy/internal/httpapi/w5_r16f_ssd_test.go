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

type w5SSDEnv struct {
	e *env
	t *testing.T
}

func w5SSDSetup(t *testing.T) (*w5SSDEnv, string, string, uuid.UUID) {
	t.Helper()
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "w5-ssd-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "w5-ssd-member", Status: "active"})
	for _, tok := range []string{adminTok, memberTok} {
		if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/me", tok, nil); code != 200 {
			t.Fatal("me failed")
		}
	}
	if err := e.st.BootstrapAdmin(context.Background(), admin, "w5-ssd-admin"); err != nil {
		t.Fatal(err)
	}
	registerTestSSDIdentity(t, e, member)
	return &w5SSDEnv{e: e, t: t}, adminTok, memberTok, member
}

func (s *w5SSDEnv) patchDesired(adminTok string, member uuid.UUID, bytes int64) (int, []byte) {
	return s.e.userDo(s.t, "PATCH", "/api/v2/lab/platform/admin/users/"+member.String()+"/ssd", adminTok,
		map[string]any{"desired_bytes": bytes, "reason": "w5"})
}

type w5Claim struct {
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

func (s *w5SSDEnv) claim() (int, w5Claim) {
	var c w5Claim
	code, body := s.e.serviceDo(s.t, "POST", "/internal/v1/storage/ssd/tasks/claim", storageToken,
		map[string]string{"worker_id": "w5"})
	_ = json.Unmarshal(body, &c)
	return code, c
}

func (s *w5SSDEnv) report(c w5Claim, status string, effective, used int64, snapshot bool) (int, []byte) {
	body := map[string]any{"task_id": c.Task.TaskID, "owner_id": c.Task.OwnerID, "revision": c.Task.Revision,
		"attempt": c.Task.Attempt, "lease_id": c.Task.LeaseID, "worker_id": "w5", "status": status}
	if effective > 0 {
		body["effective_bytes"] = effective
	}
	if used > 0 {
		body["used_bytes"] = used
	}
	if snapshot {
		body["source_snapshot_at"] = time.Now().UTC().Format(time.RFC3339)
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
	code, raw := s.e.serviceDo(s.t, "POST", "/internal/v1/storage/ssd/tasks/"+c.Task.TaskID.String()+"/report", storageToken, body)
	if code == 200 && status == "READY" && c.Task.Operation != "sync" {
		s.e.serviceDo(s.t, "POST", "/internal/v1/runtime/ssd/spaces/"+c.Task.SpaceID.String()+"/binding-status", runtimeToken,
			testBindingPayload(s.t, s.e, c.Task.OwnerID, c.Task.Revision))
	}
	return code, raw
}

func (s *w5SSDEnv) getSSD(memberTok string) []byte {
	code, body := s.e.userDo(s.t, "GET", "/api/v2/lab/platform/me/ssd", memberTok, nil)
	if code != 200 {
		s.t.Fatalf("get ssd = %d %s", code, body)
	}
	return body
}

// READY must require a positive effective size from the executor.
func TestW5SSDReadyRequiresEffectiveReport(t *testing.T) {
	s, adminTok, memberTok, member := w5SSDSetup(t)
	if code, body := s.patchDesired(adminTok, member, 1<<30); code != 200 {
		t.Fatalf("desired = %d %s", code, body)
	}
	code, c := s.claim()
	if code != 200 {
		t.Fatalf("claim = %d", code)
	}
	if code, body := s.report(c, "READY", 0, 0, false); code == 200 {
		t.Fatalf("READY without effective_bytes was accepted: %s", body)
	}
	got := string(s.getSSD(memberTok))
	if contains(got, "\"status\":\"READY\"") {
		t.Fatalf("space became READY without an effective report: %s", got)
	}
}

// A failed sync keeps the previous last_success_at and does not flip the space.
func TestW5SSDSyncFailureKeepsLastSuccess(t *testing.T) {
	s, adminTok, memberTok, member := w5SSDSetup(t)
	if code, body := s.patchDesired(adminTok, member, 1<<30); code != 200 {
		t.Fatalf("desired = %d %s", code, body)
	}
	_, c := s.claim()
	if code, body := s.report(c, "READY", 1<<30, 0, false); code != 200 {
		t.Fatalf("provision report = %d %s", code, body)
	}
	if code, body := s.e.userDo(t, "PUT", "/api/v2/lab/platform/me/ssd/sync-settings", memberTok,
		map[string]any{"enabled": true, "frequency": "daily"}); code != 200 {
		t.Fatalf("settings = %d %s", code, body)
	}
	if code, body := s.e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", memberTok, nil); code != http.StatusAccepted {
		t.Fatalf("sync = %d %s", code, body)
	}
	_, sc := s.claim()
	if code, body := s.report(sc, "READY", 1<<30, 0, true); code != 200 {
		t.Fatalf("sync report = %d %s", code, body)
	}
	_, beforeBody := s.e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd/sync-settings", memberTok, nil)
	before := string(beforeBody)
	// Second sync fails.
	if code, body := s.e.userDo(t, "POST", "/api/v2/lab/platform/me/ssd/sync", memberTok, nil); code != http.StatusAccepted {
		t.Fatalf("second sync = %d %s", code, body)
	}
	_, sc2 := s.claim()
	if code, body := s.report(sc2, "FAILED", 0, 0, false); code != 200 {
		t.Fatalf("failed report = %d %s", code, body)
	}
	_, afterBody := s.e.userDo(t, "GET", "/api/v2/lab/platform/me/ssd/sync-settings", memberTok, nil)
	after := string(afterBody)
	if !contains(before, "last_success_at") || contains(after, "\"last_success_at\":null") {
		t.Fatalf("failed sync cleared last_success_at: before=%s after=%s", before, after)
	}
}

// Shrinking below the reported usage must be refused without touching files.
func TestW5SSDShrinkBelowUsedRejected(t *testing.T) {
	s, adminTok, _, member := w5SSDSetup(t)
	if code, body := s.patchDesired(adminTok, member, 2<<30); code != 200 {
		t.Fatalf("desired = %d %s", code, body)
	}
	_, c := s.claim()
	if code, body := s.report(c, "READY", 2<<30, 1536<<20, false); code != 200 {
		t.Fatalf("report = %d %s", code, body)
	}
	if code, body := s.patchDesired(adminTok, member, 1<<30); code == 200 {
		t.Fatalf("shrink below used was accepted: %s", body)
	}
}

// A report with a wrong attempt/lease must not win the task.
func TestW5SSDReportFencing(t *testing.T) {
	s, adminTok, _, member := w5SSDSetup(t)
	if code, body := s.patchDesired(adminTok, member, 1<<30); code != 200 {
		t.Fatalf("desired = %d %s", code, body)
	}
	_, c := s.claim()
	bad := c
	bad.Task.LeaseID = uuid.New()
	if code, body := s.report(bad, "READY", 1<<30, 0, false); code == 200 {
		t.Fatalf("report with a foreign lease was accepted: %s", body)
	}
}
