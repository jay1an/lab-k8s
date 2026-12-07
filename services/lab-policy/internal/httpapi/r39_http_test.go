package httpapi_test

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR39TierRequestCountAndPartialApprovalOverHTTP(t *testing.T) {
	e := newEnv(t)
	admin, member := uuid.New(), uuid.New()
	adminTok := e.login(t, coder.User{ID: admin, Username: "r39-admin", Status: "active"})
	memberTok := e.login(t, coder.User{ID: member, Username: "r39-member", Status: "active"})
	if err := e.st.BootstrapAdmin(t.Context(), admin, "r39-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(t.Context(), member, "r39-member", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(t.Context(), `UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1`, member); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	code, raw := e.userDo(t, "POST", "/api/v2/lab/platform/requests", memberTok, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "gpu_count": 2, "duration_seconds": 3600, "reason": "two cards",
	})
	if code != http.StatusCreated {
		t.Fatalf("tier request: %d %s", code, raw)
	}
	var created struct {
		ID   uuid.UUID `json:"id"`
		Spec struct {
			GPUStandard int `json:"gpu_standard"`
		} `json:"spec"`
	}
	if err := json.Unmarshal(raw, &created); err != nil {
		t.Fatal(err)
	}
	if created.Spec.GPUStandard != 2 {
		t.Fatalf("requested count: %s", raw)
	}
	from := e.now.Format(time.RFC3339)
	until := e.now.Add(time.Hour).Format(time.RFC3339)
	code, raw = e.userDo(t, "POST", "/api/v2/lab/platform/admin/requests/"+created.ID.String()+"/approve", adminTok, map[string]any{
		"gpu_count": 1, "valid_from": from, "valid_until": until, "reason": "one card",
	})
	if code != http.StatusOK {
		t.Fatalf("approve: %d %s", code, raw)
	}
	var approved struct {
		Grant struct {
			Spec struct {
				MaxSpec struct {
					GPUStandard int `json:"gpu_standard"`
				} `json:"max_spec"`
			} `json:"spec"`
		} `json:"grant"`
	}
	if err := json.Unmarshal(raw, &approved); err != nil {
		t.Fatal(err)
	}
	if approved.Grant.Spec.MaxSpec.GPUStandard != 1 {
		t.Fatalf("partial approval: %s", raw)
	}
	code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/me/gpu-authorizations", memberTok, nil)
	if code != http.StatusOK {
		t.Fatalf("gpu authorizations: %d %s", code, raw)
	}
	for _, key := range []string{"allowed_cards", "used_cards", "remaining_cards", "account_limit_cards", "pools", "direct_eligible", "request_max_cards"} {
		if !strings.Contains(string(raw), key) {
			t.Fatalf("missing %s: %s", key, raw)
		}
	}
}
