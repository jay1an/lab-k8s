package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

func TestR57ApprovalExplicitGPULimitChange(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r57-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r57-member", Status: "active"})
	if err := e.st.BootstrapAdmin(ctx, admin, "r57-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, member, "r57-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=0 WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	code, raw := e.userDo(t, http.MethodPost, "/api/v2/lab/platform/requests", memberTok, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "gpu_count": 1, "duration_seconds": 3600, "reason": "one"})
	if code != http.StatusCreated {
		t.Fatalf("request: %d %s", code, raw)
	}
	var req struct {
		ID uuid.UUID `json:"id"`
	}
	if err := json.Unmarshal(raw, &req); err != nil {
		t.Fatal(err)
	}
	from, until := e.now.Format("2006-01-02T15:04:05Z07:00"), e.now.Add(3600*1e9).Format("2006-01-02T15:04:05Z07:00")
	body := func(change any) map[string]any {
		m := map[string]any{"gpu_count": 1, "valid_from": from, "valid_until": until, "reason": "one card"}
		if change != nil {
			m["gpu_limit_change"] = change
		}
		return m
	}
	path := "/api/v2/lab/platform/admin/requests/" + req.ID.String() + "/approve"
	// Missing explicit change: 409 with required details; limit stays zero.
	code, raw = e.userDo(t, http.MethodPost, path, adminTok, body(nil))
	if code != http.StatusConflict || !strings.Contains(string(raw), "gpu_limit_required") || !strings.Contains(string(raw), `"current":0`) || !strings.Contains(string(raw), `"required":1`) {
		t.Fatalf("limit required: %d %s", code, raw)
	}
	var limit int
	if err := e.st.Pool().QueryRow(ctx, `SELECT gpu_standard FROM budgets WHERE coder_user_id=$1`, member).Scan(&limit); err != nil || limit != 0 {
		t.Fatalf("limit changed on failure: %d %v", limit, err)
	}
	// Too-large desired is rejected and leaves the limit unchanged.
	code, raw = e.userDo(t, http.MethodPost, path, adminTok, body(map[string]any{"pool": "gpu-standard", "expected": 0, "desired": 2}))
	if code != http.StatusConflict || !strings.Contains(string(raw), "gpu_limit_required") {
		t.Fatalf("non-minimal desired: %d %s", code, raw)
	}
	// Stale expected is a conflict.
	code, raw = e.userDo(t, http.MethodPost, path, adminTok, body(map[string]any{"pool": "gpu-standard", "expected": 1, "desired": 1}))
	if code != http.StatusConflict || !strings.Contains(string(raw), "gpu_limit_changed") {
		t.Fatalf("stale expected: %d %s", code, raw)
	}
	// Wrong pool is rejected.
	code, raw = e.userDo(t, http.MethodPost, path, adminTok, body(map[string]any{"pool": "gpu-premium", "expected": 0, "desired": 1}))
	if code != http.StatusBadRequest {
		t.Fatalf("wrong pool: %d %s", code, raw)
	}
	// Explicit minimal limit change succeeds atomically.
	code, raw = e.userDo(t, http.MethodPost, path, adminTok, body(map[string]any{"pool": "gpu-standard", "expected": 0, "desired": 1}))
	if code != http.StatusOK || !strings.Contains(string(raw), `"gpu_standard":1`) {
		t.Fatalf("explicit change: %d %s", code, raw)
	}
	if err := e.st.Pool().QueryRow(ctx, `SELECT gpu_standard FROM budgets WHERE coder_user_id=$1`, member).Scan(&limit); err != nil || limit != 1 {
		t.Fatalf("limit after approval: %d %v", limit, err)
	}
	var audits int
	if err := e.st.Pool().QueryRow(ctx, `SELECT count(*) FROM audit_events WHERE action='user.gpu_limit.update' AND subject_id=$1`, member).Scan(&audits); err != nil || audits != 1 {
		t.Fatalf("limit audit: %d %v", audits, err)
	}
	// Duplicate approval cannot lower or re-use the old limit.
	code, raw = e.userDo(t, http.MethodPost, path, adminTok, body(map[string]any{"pool": "gpu-standard", "expected": 0, "desired": 1}))
	if code != http.StatusConflict {
		t.Fatalf("duplicate approval: %d %s", code, raw)
	}
}
