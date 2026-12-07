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
)

func TestR40ApprovalRejectsCountAboveAccountLimit(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r40-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r40-member", Status: "active"})
	if err := e.st.BootstrapAdmin(context.Background(), admin, "r40-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(context.Background(), member, "r40-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "gpu_count": 2, "duration_seconds": 3600, "reason": "two"})
	if code != http.StatusCreated {
		t.Fatalf("request: %d %s", code, raw)
	}
	var req struct {
		ID uuid.UUID `json:"id"`
	}
	_ = json.Unmarshal(raw, &req)
	from, until := e.now.Format(time.RFC3339), e.now.Add(time.Hour).Format(time.RFC3339)
	code, raw = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve", adminTok,
		map[string]any{"gpu_count": 2, "valid_from": from, "valid_until": until, "reason": "two"})
	if code != http.StatusConflict || !strings.Contains(string(raw), "approved_gpu_count_exceeds_account_limit") ||
		!strings.Contains(string(raw), `"account_limit_cards":1`) || !strings.Contains(string(raw), `"approved_gpu_count":2`) ||
		!strings.Contains(string(raw), `"pool":"gpu-standard"`) {
		t.Fatalf("approval cap: %d %s", code, raw)
	}
	// The request remains pending and can be partially approved.
	code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/requests/"+req.ID.String(), memberTok, nil)
	if code != 200 || !strings.Contains(string(raw), "PENDING") {
		t.Fatalf("request changed: %d %s", code, raw)
	}
	code, raw = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve", adminTok,
		map[string]any{"gpu_count": 1, "valid_from": from, "valid_until": until, "reason": "one"})
	if code != 200 || !strings.Contains(string(raw), `"gpu_scope":"tier"`) {
		t.Fatalf("partial approve: %d %s", code, raw)
	}
}

func TestR40ApprovalAtAccountLimitSucceeds(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r40b-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r40b-member", Status: "active"})
	ctx := context.Background()
	if err := e.st.BootstrapAdmin(ctx, admin, "r40b-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, member, "r40b-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "gpu_count": 2, "duration_seconds": 3600, "reason": "two"})
	if code != http.StatusCreated {
		t.Fatalf("request: %d %s", code, raw)
	}
	var req struct {
		ID uuid.UUID `json:"id"`
	}
	_ = json.Unmarshal(raw, &req)
	from, until := e.now.Format(time.RFC3339), e.now.Add(time.Hour).Format(time.RFC3339)
	code, raw = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve", adminTok,
		map[string]any{"gpu_count": 2, "valid_from": from, "valid_until": until, "reason": "two"})
	if code != http.StatusOK || !strings.Contains(string(raw), `"gpu_standard":2`) || !strings.Contains(string(raw), `"gpu_scope":"tier"`) {
		t.Fatalf("approve at limit: %d %s", code, raw)
	}
}
