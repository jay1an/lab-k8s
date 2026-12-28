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
	checkExtraCards(t, raw, "ACTIVE", 1, 2, 2)
}

func TestExtraCardsWithoutBaseAndOutsideWindow(t *testing.T) {
	e := newEnv(t)
	owner, token, _ := oneBaseOneTemporary(t, e)
	update := func(query string) {
		t.Helper()
		if result, err := e.st.Pool().Exec(t.Context(), query, owner); err != nil || result.RowsAffected() != 1 {
			t.Fatalf("update grant fixture: %v %v", result, err)
		}
	}
	read := func(state string, base, remaining int) {
		t.Helper()
		code, raw := e.userDo(t, "GET", "/api/v2/lab/platform/me/gpu-authorizations", token, nil)
		if code != http.StatusOK {
			t.Fatalf("%s: %d %s", state, code, raw)
		}
		checkExtraCards(t, raw, state, base, 1, remaining)
	}
	update("UPDATE budgets SET gpu_standard=0 WHERE coder_user_id=$1")
	read("ACTIVE", 0, 1)
	update("UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1")
	update("UPDATE grants SET valid_from=valid_from+interval '1 hour', valid_until=valid_until+interval '1 hour' WHERE subject_id=$1")
	read("SCHEDULED", 1, 0)
	update("UPDATE grants SET valid_from=valid_from-interval '2 hours', valid_until=valid_until-interval '2 hours' WHERE subject_id=$1")
	read("EXPIRED", 1, 0)
	update("UPDATE grants SET revoked_at=valid_until, revoke_reason='case' WHERE subject_id=$1")
	read("REVOKED", 1, 0)
}

func checkExtraCards(t *testing.T, raw []byte, state string, base, allowed, remaining int) {
	t.Helper()
	var response struct {
		Items []struct {
			State     string `json:"state"`
			Allowed   int    `json:"allowed_cards"`
			Used      int    `json:"used_cards"`
			Remaining int    `json:"remaining_cards"`
		} `json:"items"`
		Pools map[string]struct {
			Base      int        `json:"base_cards"`
			Extra     int        `json:"extra_cards"`
			Effective int        `json:"effective_limit_cards"`
			Remaining int        `json:"remaining_cards"`
			Until     *time.Time `json:"extra_valid_until"`
		} `json:"pools"`
	}
	if err := json.Unmarshal(raw, &response); err != nil || len(response.Items) != 1 {
		t.Fatalf("read: %v %s", err, raw)
	}
	item, pool := response.Items[0], response.Pools["gpu-standard"]
	if item.State != state || item.Allowed != allowed || item.Used != 0 || item.Remaining != remaining {
		t.Errorf("want %s, allowed %d, used 0, remaining %d; got %+v", state, allowed, remaining, item)
	}
	if pool.Base != base || pool.Extra != remaining || pool.Effective != base+remaining || pool.Remaining != base+remaining || (pool.Until != nil) != (state == "ACTIVE") {
		t.Errorf("unexpected pool for %s: %+v", state, pool)
	}
}
