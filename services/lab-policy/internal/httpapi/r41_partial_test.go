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

func TestR41ExtraPartialApprovalAndOverlap(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r41c-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r41c-member", Status: "active"})
	ctx := context.Background()
	if err := e.st.BootstrapAdmin(ctx, admin, "r41c-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, member, "r41c-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1,max_workspaces=4 WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	from, until := e.now.Format(time.RFC3339), e.now.Add(time.Hour).Format(time.RFC3339)
	create := func() uuid.UUID {
		code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, map[string]any{
			"pool": "gpu-standard", "gpu_tier": "standard", "gpu_scope": "tier_extra", "gpu_count": 2, "duration_seconds": 3600, "reason": "extra"})
		if code != http.StatusCreated {
			t.Fatalf("request: %d %s", code, raw)
		}
		var req struct {
			ID uuid.UUID `json:"id"`
		}
		_ = json.Unmarshal(raw, &req)
		return req.ID
	}
	req1 := create()
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req1.String()+"/approve", adminTok,
		map[string]any{"gpu_count": 1, "valid_from": from, "valid_until": until, "reason": "one extra"})
	if code != http.StatusOK {
		t.Fatalf("partial extra: %d %s", code, raw)
	}
	var approved struct {
		Grant struct {
			Spec struct {
				MaxSpec struct {
					GPU int `json:"gpu_standard"`
				} `json:"max_spec"`
			} `json:"spec"`
		} `json:"grant"`
	}
	if err := json.Unmarshal(raw, &approved); err != nil {
		t.Fatal(err)
	}
	if approved.Grant.Spec.MaxSpec.GPU != 1 {
		t.Fatalf("partial extra grant: %s", raw)
	}
	req2 := create()
	code, raw = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+req2.String()+"/approve", adminTok,
		map[string]any{"gpu_count": 1, "valid_from": from, "valid_until": until, "reason": "overlap"})
	if code != http.StatusConflict {
		t.Fatalf("overlapping extra grant accepted: %d %s", code, raw)
	}
}
