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

func TestR41ExtraRequestApprovalAndPoolSummary(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r41-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r41-member", Status: "active"})
	ctx := context.Background()
	if err := e.st.BootstrapAdmin(ctx, admin, "r41-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, member, "r41-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE subjects SET tier='gpu' WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1,max_workspaces=4 WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "gpu_scope": "tier_extra", "gpu_count": 2,
		"duration_seconds": 3600, "reason": "extra cards"})
	if code != http.StatusCreated || !strings.Contains(string(raw), `"gpu_scope":"tier_extra"`) {
		t.Fatalf("request: %d %s", code, raw)
	}
	var req struct {
		ID uuid.UUID `json:"id"`
	}
	_ = json.Unmarshal(raw, &req)
	from, until := e.now.Format(time.RFC3339), e.now.Add(time.Hour).Format(time.RFC3339)
	code, raw = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req.ID.String()+"/approve", adminTok,
		map[string]any{"gpu_count": 2, "valid_from": from, "valid_until": until, "reason": "extra"})
	if code != http.StatusOK || !strings.Contains(string(raw), `"gpu_scope":"tier_extra"`) {
		t.Fatalf("approve: %d %s", code, raw)
	}
	code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/me/gpu-authorizations", memberTok, nil)
	if code != 200 {
		t.Fatalf("summary: %d %s", code, raw)
	}
	for _, key := range []string{`"base_cards":1`, `"extra_cards":2`, `"effective_limit_cards":3`, `"remaining_cards":3`, `"extra_valid_until"`} {
		if !strings.Contains(string(raw), key) {
			t.Fatalf("missing %s: %s", key, raw)
		}
	}
}
